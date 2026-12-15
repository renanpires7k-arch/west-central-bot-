"""Dá o cargo 'SIGLA Membro' a quem tem a sigla de um clan no apelido (SIGLA | Nome)."""
from __future__ import annotations

import asyncio
import logging

import discord

from helpers import list_clans

log = logging.getLogger("west")

# Siglas que valem mesmo sem registro pelo painel. Adicione as suas aqui.
SIGLAS_EXTRAS = {"TSV", "CLD"}

_lock = asyncio.Lock()  # evita criar o mesmo cargo duas vezes


def sigla_do_apelido(nick: str | None) -> str | None:
    if not nick or "|" not in nick:
        return None
    return nick.split("|", 1)[0].strip().upper() or None


async def sincronizar(bot, member: discord.Member, siglas: set[str]) -> None:
    """Deixa o membro só com o cargo do clan que está no apelido."""
    if member.bot:
        return
    sigla = sigla_do_apelido(member.nick)
    if sigla not in siglas:
        sigla = None
    nomes_clan = {f"{s} Membro" for s in siglas}
    nome = f"{sigla} Membro" if sigla else None
    try:
        sobrando = [r for r in member.roles if r.name in nomes_clan and r.name != nome]
        if sobrando:
            await member.remove_roles(*sobrando, reason="Mudou de clan")
        if nome is None:
            return
        async with _lock:
            role = discord.utils.get(member.guild.roles, name=nome)
            if role is None:
                role = await member.guild.create_role(
                    name=nome, permissions=discord.Permissions.none(), reason="Cargo de clan")
        if role not in member.roles:
            await member.add_roles(role, reason="Sigla do clan no apelido")
    except discord.HTTPException as exc:
        log.warning("Cargo de clan falhou para %s: %s", member, exc)


async def _siglas(bot, guild: discord.Guild) -> set[str]:
    return SIGLAS_EXTRAS | set(await list_clans(bot, guild))


def instalar(bot) -> None:
    """Liga tudo. Chamar dentro do setup_hook."""
    feito = False

    async def ao_mudar(before: discord.Member, after: discord.Member):
        if bot.is_target(after.guild) and before.nick != after.nick:
            await sincronizar(bot, after, await _siglas(bot, after.guild))

    async def revisar_todos():
        nonlocal feito
        if feito:
            return
        feito = True
        for guild in bot.guilds:
            if not bot.is_target(guild):
                continue
            siglas = await _siglas(bot, guild)
            for member in list(guild.members):
                await sincronizar(bot, member, siglas)

    bot.add_listener(ao_mudar, "on_member_update")
    bot.add_listener(revisar_todos, "on_ready")
