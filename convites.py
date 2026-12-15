"""Comando /convite e aviso de quem convidou cada novo membro."""
from __future__ import annotations

import asyncio
import json
import logging
import os

import discord
from discord import app_commands

from data import GOLD
from helpers import get_channel, make_embed

log = logging.getLogger("west")

PASTA = os.getenv("DATA_DIR") or os.getenv("RAILWAY_VOLUME_MOUNT_PATH") or "data"
ARQUIVO = os.path.join(PASTA, "convites.json")  # código do convite -> id de quem pediu

_usos: dict[int, dict[str, tuple[int, int, int | None]]] = {}  # guild -> código -> (usos, limite, autor)
_lock = asyncio.Lock()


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

    async def carregar():
        for guild in bot.guilds:
            if bot.is_target(guild):
                try:
                    snapshot = await _foto(guild)
                    _usos[guild.id] = snapshot
                    _iniciar_ranking(bot, guild.id, snapshot)
                except discord.HTTPException as exc:
                    log.warning("Sem acesso aos convites (dê Gerenciar Servidor ao bot): %s", exc)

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
