"""Funções auxiliares usadas por todos os módulos."""
from __future__ import annotations

import logging
from typing import Iterable, Optional

import discord

from data import APPROVER_KEYS, FOOTER, GOLD, ROLE_NAMES, SEP

log = logging.getLogger("west")


def make_embed(
    title: Optional[str] = None,
    description: Optional[str] = None,
    *,
    color: int = GOLD,
    footer: Optional[str] = FOOTER,
    fields: Optional[Iterable[tuple]] = None,
) -> discord.Embed:
    embed = discord.Embed(title=title, description=description, colour=color)
    if footer:
        embed.set_footer(text=footer)
    for name, value, inline in fields or []:
        embed.add_field(name=name, value=value or "—", inline=inline)
    return embed


def get_role(bot, guild: discord.Guild, key: str) -> Optional[discord.Role]:
    """Acha o cargo pelo id salvo; se não existir, procura pelo nome."""
    ids = bot.store.guild(guild.id)["roles"]
    rid = ids.get(key)
    role = guild.get_role(rid) if rid else None
    if role is None:
        name = ROLE_NAMES.get(key)
        role = discord.utils.get(guild.roles, name=name) if name else None
        if role is not None:
            ids[key] = role.id
            bot.store.save()
    return role


def get_channel(bot, guild: discord.Guild, base: str) -> Optional[discord.TextChannel]:
    """Acha o canal pelo id salvo; se não existir, procura pelo nome-base."""
    ids = bot.store.guild(guild.id)["channels"]
    cid = ids.get(base)
    channel = guild.get_channel(cid) if cid else None
    if isinstance(channel, discord.TextChannel):
        return channel
    for c in guild.text_channels:
        if c.name == base or c.name.endswith(SEP + base):
            ids[base] = c.id
            bot.store.save()
            return c
    return None


def is_approver(bot, member: discord.abc.User) -> bool:
    """Moderador, Administrador, Pires ou quem tem permissão de administrador."""
    if not isinstance(member, discord.Member):
        return False
    if member.guild_permissions.administrator:
        return True
    for key in APPROVER_KEYS:
        role = get_role(bot, member.guild, key)
        if role is not None and role in member.roles:
            return True
    return False


async def log_action(
    bot,
    guild: discord.Guild,
    title: str,
    description: str = "",
    *,
    color: int = 0x6B4423,
    fields: Optional[Iterable[tuple]] = None,
) -> None:
    """Registra uma ação administrativa no canal logs-admin (falhas são ignoradas)."""
    channel = get_channel(bot, guild, "logs-admin")
    if channel is None:
        return
    try:
        await channel.send(
            embed=make_embed(title, description, color=color, footer="WEST CENTRAL • Registro", fields=fields),
            allowed_mentions=discord.AllowedMentions.none(),
        )
    except discord.HTTPException as exc:
        log.warning("Não consegui escrever no logs-admin: %s", exc)
