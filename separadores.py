"""Mantém separadores visuais exclusivos na lista de membros do servidor."""
from __future__ import annotations

import logging
import re

import discord

from data import COLOR_PREFIX, COLOR_KEYS, SEPARATOR_KEYS, SEPARATOR_ROLE_KEYS, STAFF_KEYS
from helpers import get_role

log = logging.getLogger("west")
CLAN_MEMBER_ROLE = re.compile(r"[A-Z0-9_-]{1,5} Membro")


def _separator_for(bot, member: discord.Member) -> discord.Role | None:
    guild = member.guild
    roles = set(member.roles)

    if any((role := get_role(bot, guild, key)) in roles for key in STAFF_KEYS):
        key = SEPARATOR_KEYS["staff"]
    else:
        membro = get_role(bot, guild, "membro")
        if membro not in roles:
            return None
        clan_role_names = {"Clan Lider", "Sub Lider", "Parceiro"}
        has_clan_role = any(
            role.name in clan_role_names
            or role.name.startswith("Clan • ")
            or CLAN_MEMBER_ROLE.fullmatch(role.name)
            for role in member.roles
        )
        if has_clan_role:
            key = SEPARATOR_KEYS["clans"]
        elif any(
            (role := get_role(bot, guild, color_key)) in roles
            and role.name.startswith(COLOR_PREFIX)
            for color_key in COLOR_KEYS
        ):
            key = SEPARATOR_KEYS["colors"]
        else:
            key = SEPARATOR_KEYS["members"]
    return get_role(bot, guild, key)


async def sincronizar(bot, member: discord.Member) -> None:
    if member.bot:
        return
    separators = [
        role for key in SEPARATOR_ROLE_KEYS
        if (role := get_role(bot, member.guild, key)) is not None
    ]
    if not separators:
        return
    target = _separator_for(bot, member)
    remove = [role for role in separators if role in member.roles and role != target]
    add = [target] if target is not None and target not in member.roles else []
    try:
        if remove:
            await member.remove_roles(*remove, reason="Atualização de separador de cargos")
        if add:
            await member.add_roles(*add, reason="Atualização de separador de cargos")
    except discord.HTTPException as exc:
        log.warning("Não consegui atualizar o separador de %s: %s", member, exc)


async def sincronizar_todos(bot, guild: discord.Guild) -> None:
    if not bot.is_target(guild):
        return
    for member in list(guild.members):
        await sincronizar(bot, member)


def instalar(bot) -> None:
    async def ao_entrar(member: discord.Member) -> None:
        if bot.is_target(member.guild):
            await sincronizar(bot, member)

    async def ao_mudar_cargos(before: discord.Member, after: discord.Member) -> None:
        if bot.is_target(after.guild) and before.roles != after.roles:
            await sincronizar(bot, after)

    bot.add_listener(ao_entrar, "on_member_join")
    bot.add_listener(ao_mudar_cargos, "on_member_update")
