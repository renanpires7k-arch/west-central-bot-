"""Alerta de spam no PV, ban temporário, anti-raid de canais e comando /bot."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import tasks

from helpers import is_approver, log_action

log = logging.getLogger("west")

SPAM_QTD, SPAM_SEGUNDOS = 5, 10
RAID_QTD, RAID_SEGUNDOS = 3, 300
PASTA = os.getenv("DATA_DIR") or os.getenv("RAILWAY_VOLUME_MOUNT_PATH") or "data"
BANS_FILE = os.path.join(PASTA, "bans_temporarios.json")

_spam: dict[tuple[int, int], tuple[str, list[float]]] = {}
_raid: dict[tuple[int, int], tuple[str, list[float]]] = {}

ACOES = {
    "mute10": ("Mute 10 min", "mute", 600),
    "mute60": ("Mute 1 hora", "mute", 3600),
    "mute1d": ("Mute 24 horas", "mute", 86400),
    "ban1d": ("Ban 1 dia", "ban", 86400),
    "ban7d": ("Ban 7 dias", "ban", 604800),
    "nada": ("Ignorar", "nada", 0),
}


def _contar(registro, chave, assinatura: str, janela: int) -> int:
    """Conta repetições seguidas da mesma assinatura dentro da janela."""
    agora = time.monotonic()
    anterior, tempos = registro.get(chave, ("", []))
    tempos = [t for t in tempos if agora - t <= janela] if anterior == assinatura else []
    tempos.append(agora)
    registro[chave] = (assinatura, tempos)
    return len(tempos)


def _ler_bans() -> list:
    try:
        with open(BANS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return []


def _salvar_bans(bans: list) -> None:
    os.makedirs(PASTA, exist_ok=True)
    with open(BANS_FILE, "w", encoding="utf-8") as f:
        json.dump(bans, f)


def _dono_id(guild: discord.Guild) -> int:
    # Defina OWNER_ID no Railway para receber os alertas; sem isso vai para o dono do servidor.
    return int(os.getenv("OWNER_ID") or guild.owner_id)


async def avisar_dono(bot, guild: discord.Guild, texto: str, view=None) -> None:
    try:
        dono = await bot.fetch_user(_dono_id(guild))
        extra = {"view": view} if view else {}
        await dono.send(texto, allowed_mentions=discord.AllowedMentions.none(), **extra)
    except discord.HTTPException as exc:
        log.warning("Não consegui mandar PV para o dono: %s", exc)


class BotaoPunir(discord.ui.DynamicItem[discord.ui.Button], template=r"punir:(?P<acao>\w+):(?P<g>\d+):(?P<u>\d+)"):
    """Botão que continua funcionando depois de reiniciar o bot."""

    def __init__(self, acao: str, guild_id: int, user_id: int):
        self.acao, self.guild_id, self.user_id = acao, guild_id, user_id
        rotulo, tipo, _ = ACOES[acao]
        estilo = {"mute": discord.ButtonStyle.primary, "ban": discord.ButtonStyle.danger}.get(tipo, discord.ButtonStyle.secondary)
        super().__init__(discord.ui.Button(label=rotulo, style=estilo, custom_id=f"punir:{acao}:{guild_id}:{user_id}"))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["acao"], int(match["g"]), int(match["u"]))

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        guild = interaction.client.get_guild(self.guild_id)
        if guild is None or interaction.user.id != _dono_id(guild):
            return
        rotulo, tipo, segundos = ACOES[self.acao]
        try:
            if tipo == "mute":
                membro = await guild.fetch_member(self.user_id)
                await membro.timeout(timedelta(seconds=segundos), reason="Spam")
            elif tipo == "ban":
                await guild.ban(discord.Object(id=self.user_id), reason=f"Spam ({rotulo})", delete_message_seconds=3600)
                bans = [b for b in _ler_bans() if not (b["g"] == guild.id and b["u"] == self.user_id)]
                bans.append({"g": guild.id, "u": self.user_id, "ate": time.time() + segundos})
                _salvar_bans(bans)
        except discord.HTTPException as exc:
            return await interaction.followup.send(f"❌ Não consegui aplicar: {exc}")
        await interaction.edit_original_response(content=f"{interaction.message.content}\n\n✅ Ação: **{rotulo}**", view=None)


@tasks.loop(minutes=1)
async def revisar_bans(bot):
    restantes = []
    for ban in _ler_bans():
        guild = bot.get_guild(ban["g"])
        if guild is None or time.time() < ban["ate"]:
            restantes.append(ban)
            continue
        try:
            await guild.unban(discord.Object(id=ban["u"]), reason="Fim do ban temporário")
        except discord.NotFound:
            pass  # já foi desbanido
        except discord.HTTPException:
            restantes.append(ban)
    _salvar_bans(restantes)


@app_commands.command(name="bot", description="Faz o bot mandar uma mensagem neste canal.")
@app_commands.describe(mensagem="Texto que o bot vai enviar")
@app_commands.guild_only()
@app_commands.default_permissions(administrator=True)
async def falar(interaction: discord.Interaction, mensagem: str):
    if not interaction.user.guild_permissions.administrator:
        return await interaction.response.send_message("Apenas administradores.", ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    await interaction.channel.send(mensagem, allowed_mentions=discord.AllowedMentions.none())
    await interaction.followup.send("✅ Enviado.", ephemeral=True)


def instalar(bot) -> None:
    """Liga tudo. Chamar dentro do setup_hook."""

    async def vigiar_spam(msg: discord.Message):
        if msg.author.bot or msg.guild is None or not bot.is_target(msg.guild) or is_approver(bot, msg.author):
            return
        assinatura = "|".join(
            [msg.content.strip().lower()]
            + [f"{a.filename}:{a.size}" for a in msg.attachments]
            + [str(s.id) for s in msg.stickers]
        )
        if not assinatura:
            return
        if _contar(_spam, (msg.guild.id, msg.author.id), assinatura, SPAM_SEGUNDOS) != SPAM_QTD:
            return
        view = discord.ui.View(timeout=None)
        for acao in ACOES:
            view.add_item(BotaoPunir(acao, msg.guild.id, msg.author.id))
        trecho = msg.content[:300] or "(anexo ou figurinha)"
        await avisar_dono(
            bot, msg.guild,
            f"🚨 **Spam** em {msg.guild.name}\n{msg.author} (ID {msg.author.id}) repetiu {SPAM_QTD}x "
            f"em até {SPAM_SEGUNDOS}s em #{msg.channel}:\n> {trecho}",
            view,
        )

    async def vigiar_canais(canal):
        guild = canal.guild
        if not bot.is_target(guild):
            return
        autor = None
        for _ in range(3):
            await asyncio.sleep(1)
            try:
                async for entry in guild.audit_logs(limit=20, action=discord.AuditLogAction.channel_create):
                    if entry.target and entry.target.id == canal.id:
                        autor = entry.user
                        break
            except discord.HTTPException as exc:
                log.warning("Anti-raid sem acesso ao registro de auditoria: %s", exc)
                return
            if autor:
                break
        if autor is None or autor.id in (bot.user.id, guild.owner_id, _dono_id(guild)):
            return
        if _contar(_raid, (guild.id, autor.id), canal.name.lower(), RAID_SEGUNDOS) != RAID_QTD:
            return
        try:
            await guild.ban(autor, reason=f"Anti-raid: {RAID_QTD} canais iguais", delete_message_seconds=3600)
            resultado = "foi banido"
        except discord.HTTPException as exc:
            resultado = f"NÃO pôde ser banido ({exc})"
        texto = f"`{autor}` (ID {autor.id}) criou {RAID_QTD} canais chamados `{canal.name}` e {resultado}."
        await avisar_dono(bot, guild, f"🛡️ **Anti-raid**\n{texto}")
        await log_action(bot, guild, "🛡️ Anti-raid", texto)

    bot.add_dynamic_items(BotaoPunir)
    bot.add_listener(vigiar_spam, "on_message")
    bot.add_listener(vigiar_canais, "on_guild_channel_create")
    bot.tree.add_command(falar)

    @revisar_bans.before_loop
    async def esperar():
        await bot.wait_until_ready()

    revisar_bans.start(bot)
