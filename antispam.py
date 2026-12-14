"""Proteção contra spam: flood, mensagens repetidas, excesso de menções e convites de outros servidores."""
from __future__ import annotations

import logging
import re
import time
from collections import defaultdict, deque
from datetime import timedelta

import discord

from helpers import log_action

log = logging.getLogger("west")

INVITE_ANY = re.compile(r"(?:discord\.gg|discord(?:app)?\.com/invite)/[A-Za-z0-9-]+", re.IGNORECASE)

FLOOD_COUNT, FLOOD_SECONDS = 6, 6        # 6 mensagens em 6 segundos
REPEAT_COUNT, REPEAT_SECONDS = 4, 30     # mesma mensagem 4x em 30 segundos
MENTION_LIMIT = 5                        # 5 ou mais menções numa mensagem
TIMEOUT_MINUTES = 10


class AntiSpam:
    def __init__(self):
        self.history: dict[tuple[int, int], deque] = defaultdict(lambda: deque(maxlen=30))

    async def check(self, bot, message: discord.Message) -> None:
        member, guild = message.author, message.guild
        if not isinstance(member, discord.Member):
            return
        perms = member.guild_permissions
        if perms.administrator or perms.manage_messages:
            return  # staff não é punida

        # 1) convites de outros servidores (só pelo registro de clan / parceria)
        if INVITE_ANY.search(message.content):
            await self._delete(message)
            await self._warn(message, "convites de outros servidores não são permitidos aqui. "
                                      "Use o registro de clan ou o pedido de parceria.")
            await log_action(bot, guild, "🔗 Convite bloqueado",
                             f"{member.mention} postou um convite em {message.channel.mention}.", color=0x8B5A2B)
            return

        # 2) excesso de menções
        if len(message.mentions) + len(message.role_mentions) >= MENTION_LIMIT or message.mention_everyone:
            await self._delete(message)
            await self._punish(bot, member, message.channel, "excesso de menções", [])
            return

        # 3) flood e repetição
        agora = time.monotonic()
        conteudo = " ".join(message.content.lower().split())
        hist = self.history[(guild.id, member.id)]
        hist.append((agora, conteudo, message.channel.id, message.id))

        recentes = [h for h in hist if agora - h[0] <= FLOOD_SECONDS]
        if len(recentes) >= FLOOD_COUNT:
            hist.clear()
            await self._punish(bot, member, message.channel, "flood de mensagens", recentes)
            return

        if conteudo:
            iguais = [h for h in hist if agora - h[0] <= REPEAT_SECONDS and h[1] == conteudo]
            if len(iguais) >= REPEAT_COUNT:
                hist.clear()
                await self._punish(bot, member, message.channel, "mensagens repetidas", iguais)

    # ── utilidades ──
    @staticmethod
    async def _delete(message: discord.Message) -> None:
        try:
            await message.delete()
        except discord.HTTPException:
            pass

    @staticmethod
    async def _warn(message: discord.Message, texto: str) -> None:
        try:
            await message.channel.send(f"{message.author.mention}, {texto}", delete_after=10,
                                       allowed_mentions=discord.AllowedMentions(users=[message.author]))
        except discord.HTTPException:
            pass

    async def _punish(self, bot, member: discord.Member, channel, motivo: str, msgs: list) -> None:
        # apaga as mensagens do spam
        for _, _, channel_id, message_id in msgs:
            ch = member.guild.get_channel(channel_id)
            if ch is not None:
                try:
                    await ch.get_partial_message(message_id).delete()
                except discord.HTTPException:
                    pass
        # castigo (timeout)
        punido = False
        try:
            await member.timeout(timedelta(minutes=TIMEOUT_MINUTES), reason=f"Anti-spam: {motivo}")
            punido = True
        except discord.HTTPException:
            log.warning("Não consegui aplicar timeout em %s", member)
        try:
            await channel.send(
                f"🚨 {member.mention} foi {'silenciado por ' + str(TIMEOUT_MINUTES) + ' minutos' if punido else 'detectado'} por **{motivo}**.",
                delete_after=15, allowed_mentions=discord.AllowedMentions(users=[member]))
        except discord.HTTPException:
            pass
        await log_action(
            bot, member.guild, "🚨 Anti-spam acionado",
            f"{member.mention} (`{member}`) — **{motivo}** em {channel.mention}.\n"
            f"Ação: {'timeout de ' + str(TIMEOUT_MINUTES) + ' min' if punido else 'mensagens apagadas (sem permissão para silenciar)'}.",
            color=0x8B1E1E,
        )
