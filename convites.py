"""Comando /convite e aviso de quem convidou cada novo membro."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from datetime import date, datetime, time as datetime_time, timedelta
from zoneinfo import ZoneInfo

import discord
from discord import app_commands, ui

from data import GOLD
from helpers import get_channel, get_role, log_action, make_embed

log = logging.getLogger("west")
FUSO_BRASILIA = ZoneInfo("America/Sao_Paulo")
DATA_PREMIO_AJUDANTE = date(2026, 12, 15)
HORARIO_PREMIO_AJUDANTE = datetime_time(15, 0)
TEMPO_RESPOSTA_PREMIO = timedelta(minutes=15)
TEMPO_CONVITE_RETORNO = 7 * 24 * 60 * 60

PASTA = os.getenv("DATA_DIR") or os.getenv("RAILWAY_VOLUME_MOUNT_PATH") or "data"
ARQUIVO = os.path.join(PASTA, "convites.json")  # código do convite -> id de quem pediu

_usos: dict[int, dict[str, tuple[int, int, int | None]]] = {}  # guild -> código -> (usos, limite, autor)
_lock = asyncio.Lock()
_award_tasks: dict[int, asyncio.Task] = {}
_award_events: dict[int, asyncio.Event] = {}


def _ler() -> dict:
    try:
        with open(ARQUIVO, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def _salvar(dados: dict) -> None:
    os.makedirs(PASTA, exist_ok=True)
    with open(ARQUIVO, "w", encoding="utf-8") as f:
        json.dump(dados, f)


async def _foto(guild: discord.Guild) -> dict:
    return {
        i.code: (i.uses or 0, i.max_uses or 0, i.inviter.id if i.inviter else None)
        for i in await guild.invites()
    }


def _iniciar_ranking(bot, guild_id: int, snapshot: dict) -> None:
    dados = bot.store.guild(guild_id)
    if "invite_counts" in dados:
        return

    solicitantes = _ler()
    contagem: dict[str, int] = {}
    for codigo, (usos, _, autor) in snapshot.items():
        autor = solicitantes.get(codigo) or autor
        if not autor or (bot.user and autor == bot.user.id):
            continue
        chave = str(autor)
        contagem[chave] = contagem.get(chave, 0) + max(0, int(usos))
    dados["invite_counts"] = contagem
    bot.store.save()


def _registrar_entrada(bot, guild_id: int, autor_id: int) -> None:
    if bot.user and autor_id == bot.user.id:
        return
    contagem = bot.store.guild(guild_id).setdefault("invite_counts", {})
    chave = str(autor_id)
    contagem[chave] = max(0, int(contagem.get(chave, 0))) + 1
    bot.store.save()


def top_convidadores(bot, guild_id: int, limite: int = 5) -> list[tuple[int, int]]:
    contagem = bot.store.guild(guild_id).get("invite_counts", {})
    ranking = [
        (int(autor_id), int(total))
        for autor_id, total in contagem.items()
        if int(total) > 0
    ]
    return sorted(ranking, key=lambda item: (-item[1], item[0]))[:limite]


def _award_state(bot, guild_id: int) -> dict:
    return bot.store.guild(guild_id).setdefault("invite_helper_award", {})


def _save_award(bot) -> None:
    bot.store.save()


def _clear_pending(state: dict) -> None:
    for key in ("pending_user_id", "pending_until", "invite_url", "response"):
        state.pop(key, None)


async def _candidate_member(
    guild: discord.Guild, user_id: int,
) -> tuple[discord.Member | None, bool | None]:
    member = guild.get_member(user_id)
    if member is not None:
        return member, True
    try:
        return await guild.fetch_member(user_id), True
    except discord.NotFound:
        return None, False
    except discord.HTTPException as exc:
        log.warning("Não consegui conferir o membro %s em %s: %s", user_id, guild.name, exc)
        return None, None


async def _grant_helper(bot, guild: discord.Guild, member: discord.Member) -> bool:
    role = get_role(bot, guild, "ajudante")
    if role is None:
        log.error("Cargo Ajudante não encontrado em %s; prêmio de convite não aplicado.", guild.name)
        return False
    try:
        if role not in member.roles:
            await member.add_roles(role, reason="Prêmio de convite — WEST CENTRAL")
        return True
    except discord.HTTPException as exc:
        log.error("Não consegui dar o cargo Ajudante para %s: %s", member, exc)
        return False


class InviteAwardView(ui.View):
    def __init__(self, bot):
        super().__init__(timeout=None)
        self.bot = bot

    async def _respond(self, interaction: discord.Interaction, accepted: bool) -> None:
        guilds = [
            guild for guild in self.bot.guilds
            if self.bot.is_target(guild)
            and _award_state(self.bot, guild.id).get("status") == "offering"
            and int(_award_state(self.bot, guild.id).get("pending_user_id", 0)) == interaction.user.id
        ]
        if not guilds:
            return await interaction.response.send_message(
                "Este convite para o cargo já expirou ou não está mais ativo.",
            )
        guild = guilds[0]
        state = _award_state(self.bot, guild.id)
        if float(state.get("pending_until", 0)) <= time.time():
            return await interaction.response.send_message(
                "O prazo de 15 minutos terminou. O prêmio será oferecido ao próximo do ranking.",
            )
        state["response"] = "yes" if accepted else "no"
        _save_award(self.bot)
        event = _award_events.setdefault(guild.id, asyncio.Event())
        event.set()
        texto = (
            "✅ Aceite registrado. Se você estiver no servidor, o cargo será entregue em instantes."
            if accepted else "Tudo bem. O prêmio será oferecido à próxima pessoa do ranking."
        )
        await interaction.response.send_message(texto)

    @ui.button(label="Sim, quero", emoji="✅", style=discord.ButtonStyle.success, custom_id="wc:invite-award:yes")
    async def accept(self, interaction: discord.Interaction, button: ui.Button):
        await self._respond(interaction, True)

    @ui.button(label="Não, obrigado", emoji="❌", style=discord.ButtonStyle.secondary, custom_id="wc:invite-award:no")
    async def decline(self, interaction: discord.Interaction, button: ui.Button):
        await self._respond(interaction, False)


async def _send_award_offer(bot, guild: discord.Guild, state: dict, user_id: int, count: int) -> bool:
    member, in_server = await _candidate_member(guild, user_id)
    if in_server is None:
        return False
    if in_server and member and member.bot:
        return False

    invite_url = ""
    if not in_server:
        channel = get_channel(bot, guild, "verificar-se")
        if channel is None:
            log.warning("Não há canal de verificação para convidar de volta o usuário %s.", user_id)
            return False
        try:
            invite = await channel.create_invite(
                max_age=TEMPO_CONVITE_RETORNO,
                max_uses=0,
                unique=True,
                reason="Convite de retorno para prêmio de convites",
            )
            invite_url = invite.url
        except discord.HTTPException as exc:
            log.warning("Não consegui criar convite de retorno para %s: %s", user_id, exc)
            return False

    try:
        user = await bot.fetch_user(user_id)
    except discord.HTTPException as exc:
        log.warning("Não consegui localizar o convidador %s: %s", user_id, exc)
        return False
    if user.bot:
        return False

    linhas = [
        f"Você está em **1º lugar** no ranking de convites da **{guild.name}**, com **{count}** entrada(s).",
        "Você quer receber o cargo **Ajudante**?",
    ]
    if not in_server:
        linhas.append(
            "Você saiu do servidor. Se aceitar, entre novamente pelo convite abaixo; "
            "o cargo será entregue quando sua conta voltar."
        )
        linhas.append(invite_url)
    embed = make_embed("🏆 Prêmio de convites", "\n\n".join(linhas), color=GOLD)
    state["pending_user_id"] = user_id
    state["pending_until"] = time.time() + TEMPO_RESPOSTA_PREMIO.total_seconds()
    state["invite_url"] = invite_url
    state["status"] = "offering"
    state.pop("response", None)
    _save_award(bot)
    try:
        await user.send(embed=embed, view=InviteAwardView(bot))
    except discord.HTTPException as exc:
        log.info("Não consegui enviar a oferta de Ajudante para %s: %s", user_id, exc)
        return False
    return True


async def _run_helper_award(bot, guild: discord.Guild) -> None:
    state = _award_state(bot, guild.id)
    if state.get("date") != DATA_PREMIO_AJUDANTE.isoformat():
        counts = bot.store.guild(guild.id).get("invite_counts", {})
        ranking = top_convidadores(bot, guild.id, limite=max(1, len(counts)))
        state.clear()
        state.update({
            "date": DATA_PREMIO_AJUDANTE.isoformat(),
            "candidates": [user_id for user_id, _ in ranking if user_id != guild.owner_id],
            "index": 0,
            "status": "running",
        })
        _save_award(bot)
    if state.get("status") in {"complete", "waiting_join", "error"}:
        return

    candidates = [int(user_id) for user_id in state.get("candidates", [])]
    while int(state.get("index", 0)) < len(candidates):
        index = int(state.get("index", 0))
        user_id = int(state.get("pending_user_id") or candidates[index])
        ranking = dict(top_convidadores(
            bot, guild.id, limite=max(1, len(bot.store.guild(guild.id).get("invite_counts", {}))),
        ))
        count = ranking.get(user_id, 0)
        deadline = float(state.get("pending_until", 0))
        event = _award_events.setdefault(guild.id, asyncio.Event())
        event.clear()
        if state.get("status") != "offering" or int(state.get("pending_user_id", 0)) != user_id:
            if not await _send_award_offer(bot, guild, state, user_id, count):
                state["index"] = index + 1
                _clear_pending(state)
                state["status"] = "running"
                _save_award(bot)
                continue
            deadline = float(state["pending_until"])
        elif deadline <= time.time():
            state["index"] = index + 1
            _clear_pending(state)
            state["status"] = "running"
            _save_award(bot)
            continue
        elif not state.get("response"):
            # Re-send after a restart so the current candidate can still respond.
            try:
                user = await bot.fetch_user(user_id)
                invite_url = state.get("invite_url", "")
                desc = (
                    f"Você está em **1º lugar** no ranking de convites da **{guild.name}**, com **{count}** entrada(s).\n\n"
                    "Você quer receber o cargo **Ajudante**?"
                )
                if invite_url:
                    desc += f"\n\nVocê saiu do servidor. Se aceitar, volte pelo convite:\n{invite_url}"
                await user.send(
                    embed=make_embed("🏆 Prêmio de convites", desc, color=GOLD),
                    view=InviteAwardView(bot),
                )
            except discord.HTTPException as exc:
                log.info("Não consegui reenviar a oferta para %s: %s", user_id, exc)

        remaining = max(0, deadline - time.time())
        if not state.get("response"):
            try:
                await asyncio.wait_for(event.wait(), timeout=remaining)
            except asyncio.TimeoutError:
                pass

        response = state.get("response")
        if response == "yes":
            member, in_server = await _candidate_member(guild, user_id)
            if in_server and member:
                if await _grant_helper(bot, guild, member):
                    state["status"] = "complete"
                    state["winner_id"] = user_id
                    _clear_pending(state)
                    _save_award(bot)
                    await log_action(
                        bot,
                        guild,
                        "🏆 Cargo Ajudante por convites",
                        f"{member.mention} aceitou o prêmio com **{count}** convite(s) registrados.",
                        color=GOLD,
                    )
                    return
                state["status"] = "error"
                _save_award(bot)
                return
            if in_server is None:
                state["status"] = "error"
                _save_award(bot)
                return
            state["status"] = "waiting_join"
            state["winner_id"] = user_id
            _save_award(bot)
            return

        state["index"] = index + 1
        _clear_pending(state)
        state["status"] = "running"
        _save_award(bot)

    state["status"] = "complete"
    state["result"] = "no_eligible_candidates"
    _save_award(bot)
    log.info("Prêmio de Ajudante concluído sem candidato elegível em %s.", guild.name)


async def _schedule_helper_award(bot, guild: discord.Guild) -> None:
    today = datetime.now(FUSO_BRASILIA).date()
    if today > DATA_PREMIO_AJUDANTE:
        log.info("Data do prêmio de Ajudante (%s) já passou em %s.", DATA_PREMIO_AJUDANTE, guild.name)
        return
    target = datetime.combine(
        DATA_PREMIO_AJUDANTE,
        HORARIO_PREMIO_AJUDANTE,
        tzinfo=FUSO_BRASILIA,
    )
    delay = (target - datetime.now(FUSO_BRASILIA)).total_seconds()
    if delay > 0:
        await asyncio.sleep(delay)
    state = _award_state(bot, guild.id)
    if state.get("date") == DATA_PREMIO_AJUDANTE.isoformat() and state.get("status") in {
        "complete", "waiting_join", "error",
    }:
        return
    await _run_helper_award(bot, guild)


def _start_helper_award(bot, guild: discord.Guild) -> None:
    task = _award_tasks.get(guild.id)
    if task and not task.done():
        return
    task = asyncio.create_task(_schedule_helper_award(bot, guild))
    _award_tasks[guild.id] = task
    task.add_done_callback(lambda completed, gid=guild.id: _award_tasks.pop(gid, None))


async def _award_joined(bot, member: discord.Member) -> None:
    guild = member.guild
    if not bot.is_target(guild):
        return
    state = _award_state(bot, guild.id)
    if state.get("status") != "waiting_join" or int(state.get("winner_id", 0)) != member.id:
        return
    if await _grant_helper(bot, guild, member):
        state["status"] = "complete"
        _save_award(bot)
        await log_action(
            bot,
            guild,
            "🏆 Cargo Ajudante por convites",
            f"{member.mention} voltou ao servidor e recebeu o cargo do prêmio de convites.",
            color=GOLD,
        )
        try:
            await member.send("✅ Bem-vindo de volta! O cargo **Ajudante** do prêmio de convites foi aplicado.")
        except discord.HTTPException as exc:
            log.info("Não consegui confirmar o prêmio por DM para %s: %s", member.id, exc)
    else:
        state["status"] = "error"
        _save_award(bot)


@app_commands.command(name="convite", description="Gera o seu link de convite do servidor.")
@app_commands.guild_only()
async def convite(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    bot, guild = interaction.client, interaction.guild
    canal = get_channel(bot, guild, "verificar-se")
    if canal is None:
        return await interaction.followup.send("Canal de verificação não encontrado.", ephemeral=True)
    try:
        async with _lock:
            dados = _ler()
            ativos = {i.code for i in await guild.invites()}
            codigo = next((c for c, u in dados.items() if u == interaction.user.id and c in ativos), None)
            if codigo is None:
                novo = await canal.create_invite(max_age=0, max_uses=0, unique=True, reason=f"/convite de {interaction.user}")
                codigo = novo.code
                dados[codigo] = interaction.user.id
                _salvar(dados)
                _usos.setdefault(guild.id, {})[codigo] = (0, 0, bot.user.id)
    except discord.HTTPException as exc:
        log.warning("Falha ao criar convite: %s", exc)
        return await interaction.followup.send("Não consegui criar o convite. Avise a administração.", ephemeral=True)
    await interaction.followup.send(f"🤠 Seu convite: https://discord.gg/{codigo}", ephemeral=True)


def instalar(bot) -> None:
    """Liga tudo. Chamar dentro do setup_hook."""
    bot.add_view(InviteAwardView(bot))

    async def carregar():
        for guild in bot.guilds:
            if bot.is_target(guild):
                try:
                    snapshot = await _foto(guild)
                    _usos[guild.id] = snapshot
                    _iniciar_ranking(bot, guild.id, snapshot)
                except discord.HTTPException as exc:
                    log.warning("Sem acesso aos convites (dê Gerenciar Servidor ao bot): %s", exc)
                _start_helper_award(bot, guild)

    async def award_joined(member: discord.Member):
        if bot.is_target(member.guild):
            await _award_joined(bot, member)

    async def criado(invite: discord.Invite):
        if invite.guild:
            autor = invite.inviter.id if invite.inviter else None
            _usos.setdefault(invite.guild.id, {})[invite.code] = (invite.uses or 0, invite.max_uses or 0, autor)

    async def entrou(member: discord.Member):
        guild = member.guild
        if member.bot or not bot.is_target(guild):
            return
        codigo = autor = None
        async with _lock:
            antes = _usos.get(guild.id)
            try:
                agora = await _foto(guild)
            except discord.HTTPException as exc:
                log.warning("Não consegui ler os convites: %s", exc)
                agora = None
            if antes is not None and agora is not None:
                usados = [c for c, v in agora.items() if v[0] > antes.get(c, (0,))[0]]
                if not usados:  # convite de uso limitado some ao atingir o limite
                    usados = [c for c, v in antes.items() if c not in agora and v[1] and v[0] == v[1] - 1]
                if len(usados) == 1:
                    codigo = usados[0]
                    autor = _ler().get(codigo) or (agora.get(codigo) or antes[codigo])[2]
            if agora is not None:
                _usos[guild.id] = agora
        if autor:
            _registrar_entrada(bot, guild.id, autor)
        canal = get_channel(bot, guild, "boas-vindas")
        if canal is None:
            return
        quem = f"Convidado por <@{autor}>." if autor else "Não consegui identificar quem convidou."
        try:
            await canal.send(
                embed=make_embed("📥 Chegou gente nova", f"{member.mention} entrou no servidor.\n{quem}", color=GOLD),
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.HTTPException as exc:
            log.warning("Falha ao avisar entrada: %s", exc)

    bot.tree.add_command(convite)
    bot.add_listener(carregar, "on_ready")
    bot.add_listener(criado, "on_invite_create")
    bot.add_listener(entrou, "on_member_join")
    bot.add_listener(award_joined, "on_member_join")
