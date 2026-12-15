"""Guerra de clãs.

Fluxo:
1. O canal guerra-de-clãs é somente leitura. O bot publica um painel com o botão ANUNCIAR COMBATE.
2. Só quem tem o cargo "Clan Lider" consegue usar o botão. Abre um formulário (clan, adversário, início, término, data).
3. O bot publica o anúncio da guerra no canal.
4. Quando a guerra termina, o bot manda uma mensagem privada (DM) para o líder que anunciou, com o botão
   "Registrar resultado" (placar, quem ganhou, observação).
5. O resultado é publicado no canal como resposta ao anúncio.

Tudo é guardado nas próprias mensagens do canal (o "ref" no rodapé do anúncio), então nada se perde se o bot reiniciar.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from datetime import date, datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

import discord
from discord import ui

from data import BEIGE, GOLD, GREEN, RED
from helpers import get_channel, get_role, log_action, make_embed

log = logging.getLogger("west")

CANAL = "guerra-de-clãs"
CANAL_RESULTADOS = "resultados-da-guerra"
TZ = ZoneInfo(os.getenv("TZ_NAME") or "America/Sao_Paulo")
PANEL_FOOTER = "WEST CENTRAL • Painel de Guerra"
REF_RE = re.compile(r"ref (\d+)\.(\d+)\.(\d+)\.([AWC])$")  # líder.início.fim.estado
HORA_RE = re.compile(r"^(\d{1,2})\s*(?:[:hH]\s*(\d{1,2})?)?$")
DATA_RE = re.compile(r"^(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?$")

ESTADOS = {
    "A": ("⚔ GUERRA DE CLÃS — AGENDADA", GOLD),
    "W": ("⚔ GUERRA DE CLÃS — AGUARDANDO RESULTADO", BEIGE),
    "C": ("⚔ GUERRA DE CLÃS — ENCERRADA", GREEN),
}

COOLDOWNS: dict[int, float] = {}
PROCESSING: set[int] = set()
PANEL_OK: set[int] = set()
AVISADOS: set[int] = set()
NO_MENTIONS = discord.AllowedMentions.none()


def aviso(texto: str) -> discord.Embed:
    return make_embed("⚠️ Atenção", texto, color=RED)


async def reply(interaction: discord.Interaction, *, embed: discord.Embed) -> None:
    if interaction.response.is_done():
        await interaction.followup.send(embed=embed, ephemeral=True)
    else:
        await interaction.response.send_message(embed=embed, ephemeral=True)


# ── horários ─────────────────────────────────────────────────────────────────
def parse_hora(texto: str) -> Optional[tuple[int, int]]:
    m = HORA_RE.match(texto.strip())
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2) or 0)
    return (h, mi) if h < 24 and mi < 60 else None


def parse_data(texto: str, hoje: date) -> Optional[date]:
    m = DATA_RE.match(texto.strip())
    if not m:
        return None
    dia, mes = int(m.group(1)), int(m.group(2))
    ano = int(m.group(3)) if m.group(3) else hoje.year
    if ano < 100:
        ano += 2000
    try:
        d = date(ano, mes, dia)
    except ValueError:
        return None
    if not m.group(3) and d < hoje - timedelta(days=200):  # "05/01" digitado em dezembro = janeiro do ano que vem
        d = date(ano + 1, mes, dia)
    return d


def calcular_horarios(inicio: str, fim: str, data: str) -> tuple[datetime, datetime]:
    agora = datetime.now(TZ)
    hi, hf = parse_hora(inicio), parse_hora(fim)
    if hi is None:
        raise ValueError("A **hora de início** não é válida. Use o formato `20:00` ou `20h30`.")
    if hf is None:
        raise ValueError("A **hora de término** não é válida. Use o formato `21:30` ou `21h30`.")
    if data.strip():
        dia = parse_data(data, agora.date())
        if dia is None:
            raise ValueError("A **data** não é válida. Use `DD/MM`, por exemplo `25/12`.")
    else:
        dia = agora.date()
    inicio_dt = datetime(dia.year, dia.month, dia.day, hi[0], hi[1], tzinfo=TZ)
    fim_dt = datetime(dia.year, dia.month, dia.day, hf[0], hf[1], tzinfo=TZ)
    if fim_dt <= inicio_dt:  # terminou depois da meia-noite
        fim_dt += timedelta(days=1)
    if fim_dt <= agora:
        raise ValueError("Esse horário já passou. Se a guerra é em outro dia, preencha a **data** (`DD/MM`).")
    if fim_dt - inicio_dt > timedelta(hours=12):
        raise ValueError("A guerra não pode durar mais de 12 horas.")
    if inicio_dt - agora > timedelta(days=30):
        raise ValueError("Só dá para anunciar guerras dos próximos 30 dias.")
    return inicio_dt, fim_dt


# ── embeds ───────────────────────────────────────────────────────────────────
def panel_embed() -> discord.Embed:
    return make_embed(
        "⚔ GUERRA DE CLÃS",
        "Vai ter combate? **Líderes de clan** anunciam por aqui!\n\n"
        "Clique em **ANUNCIAR COMBATE** e informe:\n"
        "• o nome do seu clan e do clan adversário\n"
        "• a hora de início e a hora de término\n\n"
        "Quando a guerra terminar, o bot manda uma **mensagem privada** para você perguntar o **placar**, "
        "**quem ganhou** e uma **observação**. O resultado é publicado em **#resultados-da-guerra**. "
        "Deixe suas mensagens privadas liberadas.\n\n"
        "*Este canal é só leitura: use apenas o botão.*",
        color=GOLD, footer=PANEL_FOOTER,
    )


def war_embed(clan: str, rival: str, leader: int, start: int, end: int, state: str = "A") -> discord.Embed:
    titulo, cor = ESTADOS[state]
    return make_embed(
        titulo, f"**{clan}**  ⚔  **{rival}**", color=cor,
        footer=f"WEST CENTRAL • Guerra de clãs • ref {leader}.{start}.{end}.{state}",
        fields=[
            ("🏰 Clan", clan, True),
            ("🛡 Adversário", rival, True),
            ("📣 Anunciado por", f"<@{leader}>", True),
            ("🕒 Início", f"<t:{start}:F>\n<t:{start}:R>", True),
            ("🏁 Término", f"<t:{end}:F>\n<t:{end}:R>", True),
        ],
    )


def ref_of(message: discord.Message) -> Optional[tuple[int, int, int, str]]:
    if not message.embeds or not message.embeds[0].footer or not message.embeds[0].footer.text:
        return None
    m = REF_RE.search(message.embeds[0].footer.text)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4)) if m else None


def field_value(embed: discord.Embed, prefix: str) -> str:
    for f in embed.fields:
        if f.name.endswith(prefix):
            return f.value
    return "?"


async def set_state(message: discord.Message, state: str, extra_fields: Optional[list] = None) -> None:
    leader, start, end, _ = ref_of(message)
    titulo, cor = ESTADOS[state]
    emb = message.embeds[0].copy()
    emb.title, emb.colour = titulo, cor
    emb.set_footer(text=f"WEST CENTRAL • Guerra de clãs • ref {leader}.{start}.{end}.{state}")
    for nome, valor, inline in extra_fields or []:
        emb.add_field(name=nome, value=valor, inline=inline)
    await message.edit(embed=emb)


# ── painel (sempre no fim do canal) ──────────────────────────────────────────
async def refresh_panel(bot, guild: discord.Guild, channel: discord.TextChannel) -> None:
    mensagens = bot.store.guild(guild.id)["messages"]
    antigo = mensagens.get("guerra_panel")
    if antigo:
        try:
            await channel.get_partial_message(antigo).delete()
        except discord.HTTPException:
            pass
    nova = await channel.send(embed=panel_embed(), view=WarView())
    mensagens["guerra_panel"] = nova.id
    bot.store.save()


async def ensure_panel(bot, guild: discord.Guild, channel: discord.TextChannel) -> None:
    mensagens = bot.store.guild(guild.id)["messages"]
    pid = mensagens.get("guerra_panel")
    if pid:
        try:
            await channel.fetch_message(pid)
            log.info("Guerra de clãs: painel já existe em #%s", channel.name)
            return
        except discord.NotFound:
            pass
        except discord.HTTPException:
            return
    async for m in channel.history(limit=200):
        if m.author.id == bot.user.id and m.embeds and m.embeds[0].footer and m.embeds[0].footer.text == PANEL_FOOTER:
            mensagens["guerra_panel"] = m.id
            bot.store.save()
            log.info("Guerra de clãs: painel já existe em #%s", channel.name)
            return
    await refresh_panel(bot, guild, channel)
    log.info("Guerra de clãs: painel publicado em #%s", channel.name)


# ── anunciar combate ─────────────────────────────────────────────────────────
class WarModal(ui.Modal, title="Anunciar combate"):
    clan = ui.TextInput(label="Nome do seu clan", max_length=32)
    rival = ui.TextInput(label="Nome do clan adversário", max_length=32)
    inicio = ui.TextInput(label="Hora de início (ex.: 20:00)", placeholder="20:00", max_length=8)
    termino = ui.TextInput(label="Hora de término (ex.: 21:30)", placeholder="21:30", max_length=8)
    dia = ui.TextInput(label="Data (DD/MM) — vazio = hoje", placeholder="25/12", max_length=10, required=False)

    async def on_submit(self, interaction: discord.Interaction):
        bot, guild = interaction.client, interaction.guild
        try:
            inicio_dt, fim_dt = calcular_horarios(self.inicio.value, self.termino.value, self.dia.value)
        except ValueError as exc:
            return await reply(interaction, embed=aviso(f"{exc}\nClique em **ANUNCIAR COMBATE** e tente de novo."))
        canal = get_channel(bot, guild, CANAL)
        if canal is None:
            return await reply(interaction, embed=aviso("O canal de guerra não foi encontrado. Avise a administração."))
        await interaction.response.defer(ephemeral=True)
        start, end = int(inicio_dt.timestamp()), int(fim_dt.timestamp())
        clan, rival = self.clan.value.strip(), self.rival.value.strip()
        msg = await canal.send(embed=war_embed(clan, rival, interaction.user.id, start, end), allowed_mentions=NO_MENTIONS)
        COOLDOWNS[interaction.user.id] = time.time() + 120
        try:
            await refresh_panel(bot, guild, canal)
        except discord.HTTPException:
            pass
        await interaction.followup.send(embed=make_embed(
            "⚔ Combate anunciado!",
            f"Seu anúncio foi publicado em {canal.mention}.\nQuando a guerra terminar (<t:{end}:t>), "
            "eu te mando uma mensagem privada para registrar o resultado.", color=GREEN), ephemeral=True)
        await log_action(bot, guild, "⚔ Guerra anunciada",
                         f"{interaction.user.mention} anunciou **{clan}** x **{rival}** — <t:{start}:f> até <t:{end}:t>.\n{msg.jump_url}")


class WarView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @ui.button(label="ANUNCIAR COMBATE", emoji="⚔️", style=discord.ButtonStyle.danger, custom_id="wc:war:announce")
    async def announce(self, interaction: discord.Interaction, button: ui.Button):
        bot, guild, member = interaction.client, interaction.guild, interaction.user
        lider = get_role(bot, guild, "clan_lider")
        if lider is None or lider not in member.roles:
            return await reply(interaction, embed=aviso(
                "Apenas **líderes de clan** (cargo **Clan Lider**) podem anunciar combates. "
                "Registre o seu clan em #registrar-clan para receber o cargo."))
        falta = int(COOLDOWNS.get(member.id, 0) - time.time())
        if falta > 0:
            return await reply(interaction, embed=aviso(f"Você acabou de anunciar um combate. Aguarde {falta}s."))
        await interaction.response.send_modal(WarModal())


# ── resultado da guerra ──────────────────────────────────────────────────────
async def load_announcement(client: discord.Client, channel_id: int, message_id: int) -> Optional[discord.Message]:
    canal = client.get_channel(channel_id)
    if canal is None:
        try:
            canal = await client.fetch_channel(channel_id)
        except discord.HTTPException:
            return None
    try:
        return await canal.fetch_message(message_id)
    except discord.HTTPException:
        return None


def result_ref(message: Optional[discord.Message]) -> Optional[tuple[int, int]]:
    if message is None or not message.embeds or not message.embeds[0].footer or not message.embeds[0].footer.text:
        return None
    partes = message.embeds[0].footer.text.split("|")
    if len(partes) != 4 or partes[0] != "wc" or partes[1] != "warres":
        return None
    return int(partes[2]), int(partes[3])


def _norm(texto: str) -> str:
    return " ".join(texto.lower().split())


class WarResultModal(ui.Modal, title="Resultado da guerra"):
    placar = ui.TextInput(label="Placar (ex.: 10 x 8)", max_length=30)
    vencedor = ui.TextInput(label="Quem ganhou? (nome do clan ou empate)", max_length=40)
    obs = ui.TextInput(label="Observação (opcional)", style=discord.TextStyle.paragraph, required=False, max_length=500)

    def __init__(self, channel_id: int, message_id: int):
        super().__init__()
        self.channel_id, self.message_id = channel_id, message_id

    async def on_submit(self, interaction: discord.Interaction):
        if self.message_id in PROCESSING:
            return await reply(interaction, embed=aviso("Seu resultado já está sendo registrado."))
        PROCESSING.add(self.message_id)
        try:
            await interaction.response.defer(ephemeral=True)
            ann = await load_announcement(interaction.client, self.channel_id, self.message_id)
            ref = ref_of(ann) if ann else None
            if ann is None or ref is None:
                return await interaction.followup.send(embed=aviso("Não encontrei o anúncio dessa guerra (talvez tenha sido apagado)."), ephemeral=True)
            if ref[3] == "C":
                return await interaction.followup.send(embed=aviso("O resultado dessa guerra já foi registrado."), ephemeral=True)

            clan, rival = field_value(ann.embeds[0], "Clan"), field_value(ann.embeds[0], "Adversário")
            v = self.vencedor.value.strip()
            if _norm(v) == _norm(clan):
                v = clan
            elif _norm(v) == _norm(rival):
                v = rival
            elif _norm(v) in ("empate", "empatou", "empatado"):
                v = "Empate"
            obs = self.obs.value.strip()

            campos = [("📊 Placar", self.placar.value.strip(), True), ("🏆 Vencedor", v, True),
                      ("📣 Registrado por", f"<@{ref[0]}>", True),
                      ("🕒 Guerra", f"<t:{ref[1]}:f> → <t:{ref[2]}:t>", False),
                      ("⚔ Anúncio", f"[Ver anúncio]({ann.jump_url})", True)]
            if obs:
                campos.append(("📝 Observação", obs, False))
            resultado = make_embed("🏁 RESULTADO DA GUERRA", f"**{clan}**  ⚔  **{rival}**", color=GREEN,
                                   footer="WEST CENTRAL • Resultado", fields=campos)
            destino = get_channel(interaction.client, ann.guild, CANAL_RESULTADOS)
            if destino is not None:
                res_msg = await destino.send(embed=resultado, allowed_mentions=NO_MENTIONS)
            else:  # canal de resultados ainda não existe: responde no próprio anúncio
                res_msg = await ann.reply(embed=resultado, mention_author=False, allowed_mentions=NO_MENTIONS)
            await set_state(ann, "C", [("📊 Resultado", f"{self.placar.value.strip()} • Vencedor: {v}\n[Ver resultado completo]({res_msg.jump_url})", False)])

            if interaction.message is not None:  # tira o botão da DM
                try:
                    await interaction.message.edit(view=None)
                except discord.HTTPException:
                    pass
            await interaction.followup.send(embed=make_embed(
                "✅ Resultado registrado!", f"Publicado em {res_msg.channel.mention}. Obrigado!", color=GREEN), ephemeral=True)
            await log_action(interaction.client, ann.guild, "🏁 Resultado de guerra",
                             f"**{clan}** x **{rival}** — placar **{self.placar.value.strip()}**, vencedor **{v}**.\n{ann.jump_url}")
            try:
                await refresh_panel(interaction.client, ann.guild, ann.channel)
            except discord.HTTPException:
                pass
        finally:
            PROCESSING.discard(self.message_id)


class WarResultView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @ui.button(label="Registrar resultado", emoji="🏁", style=discord.ButtonStyle.success, custom_id="wc:war:result")
    async def result(self, interaction: discord.Interaction, button: ui.Button):
        ref = result_ref(interaction.message)
        if ref is None:
            return await reply(interaction, embed=aviso("Não consegui ler essa solicitação."))
        ann = await load_announcement(interaction.client, ref[0], ref[1])
        info = ref_of(ann) if ann else None
        if ann is None or info is None:
            return await reply(interaction, embed=aviso("Não encontrei o anúncio dessa guerra (talvez tenha sido apagado)."))
        if interaction.user.id != info[0]:
            return await reply(interaction, embed=aviso("Só o líder que anunciou a guerra pode registrar o resultado."))
        if info[3] == "C":
            return await reply(interaction, embed=aviso("O resultado dessa guerra já foi registrado."))
        if info[3] == "A":
            return await reply(interaction, embed=aviso("Essa guerra ainda não terminou."))
        await interaction.response.send_modal(WarResultModal(ref[0], ref[1]))


# ── rotina em segundo plano ──────────────────────────────────────────────────
async def finish_war(bot, guild: discord.Guild, canal: discord.TextChannel, msg: discord.Message) -> None:
    """A guerra acabou: marca como 'aguardando resultado' e pergunta o resultado ao líder por DM."""
    if msg.id in PROCESSING:
        return
    PROCESSING.add(msg.id)
    try:
        leader, start, end, _ = ref_of(msg)
        clan, rival = field_value(msg.embeds[0], "Clan"), field_value(msg.embeds[0], "Adversário")
        await set_state(msg, "W")  # marca primeiro: assim nunca pergunta duas vezes

        embed = make_embed(
            "⚔ Como foi a guerra?",
            f"A guerra **{clan}** x **{rival}** que você anunciou em **{guild.name}** terminou.\n\n"
            "Clique no botão abaixo e me conte:\n• o **placar**\n• **quem ganhou**\n• uma **observação** (opcional)",
            color=BEIGE, footer=f"wc|warres|{canal.id}|{msg.id}")
        try:
            user = await bot.fetch_user(leader)
            await user.send(embed=embed, view=WarResultView())
            await log_action(bot, guild, "📨 Resultado solicitado", f"Mandei DM para <@{leader}> pedindo o resultado de **{clan}** x **{rival}**.")
        except discord.HTTPException:
            # DM bloqueada: o mesmo botão vai para o canal (só o líder consegue usar)
            await canal.send(
                content=f"<@{leader}>",
                embed=make_embed(
                    "⚔ Como foi a guerra?",
                    f"A guerra **{clan}** x **{rival}** terminou, mas **não consegui te enviar mensagem privada**. "
                    "Registre o resultado pelo botão abaixo (e libere suas mensagens privadas na próxima).",
                    color=BEIGE, footer=f"wc|warres|{canal.id}|{msg.id}"),
                view=WarResultView(), allowed_mentions=discord.AllowedMentions(users=[discord.Object(id=leader)]))
            await log_action(bot, guild, "⚠️ DM bloqueada", f"Não consegui mandar DM para <@{leader}>; o botão foi para o canal.")
    finally:
        PROCESSING.discard(msg.id)


async def tick(bot) -> None:
    agora = int(time.time())
    for guild in bot.guilds:
        if hasattr(bot, "is_target") and not bot.is_target(guild):
            continue
        canal = get_channel(bot, guild, CANAL)
        if canal is None:
            if guild.id not in AVISADOS:
                AVISADOS.add(guild.id)
                log.warning("Guerra de clãs: não encontrei o canal '%s' em %s. Confira o nome em data.py e rode /west setup.", CANAL, guild.name)
            continue
        AVISADOS.discard(guild.id)
        if guild.id not in PANEL_OK:
            try:
                await ensure_panel(bot, guild, canal)
                PANEL_OK.add(guild.id)
            except discord.HTTPException as exc:
                log.warning("Guerra de clãs: não consegui publicar o painel em #%s (%s). O bot precisa ver e escrever no canal.", canal.name, exc)
        async for msg in canal.history(limit=50):
            if msg.author.id != bot.user.id:
                continue
            info = ref_of(msg)
            if info and info[3] == "A" and info[2] <= agora:
                await finish_war(bot, guild, canal, msg)


def instalar(bot) -> None:
    """Chame em setup_hook: registra os botões e liga a rotina que confere o fim das guerras."""
    bot.add_view(WarView())
    bot.add_view(WarResultView())
    log.info("Guerra de clãs: módulo ativo (fuso %s)", TZ)

    async def runner():
        await bot.wait_until_ready()
        while not bot.is_closed():
            try:
                await tick(bot)
            except Exception:
                log.exception("Erro na rotina de guerras")
            await asyncio.sleep(30)

    bot._guerra_task = asyncio.create_task(runner())
