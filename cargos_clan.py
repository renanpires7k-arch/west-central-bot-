"""Dá o cargo 'SIGLA Membro' a quem tem a sigla de um clan no apelido (SIGLA | Nome)."""
from __future__ import annotations

import asyncio
import logging
import re

import discord

log = logging.getLogger("west")

# Cargos criados por este módulo: 'SIGLA Membro' (sigla de 1 a 5 caracteres)
CARGO_CLAN = re.compile(r"[A-Z0-9_-]{1,5} Membro")

_lock = asyncio.Lock()  # evita criar o mesmo cargo duas vezes


def sigla_do_apelido(nick: str | None) -> str | None:
    if not nick or "|" not in nick:
        return None
    sigla = nick.split("|", 1)[0].strip().upper()
    return sigla if re.fullmatch(r"[A-Z0-9_-]{1,5}", sigla) else None


async def sincronizar(bot, member: discord.Member) -> None:
    """Deixa o membro só com o cargo do clan que está no apelido."""
    if member.bot:
        return
    sigla = sigla_do_apelido(member.nick)
    removidos = bot.store.guild(member.guild.id).get("removed_clans", [])
    if sigla in removidos:
        sigla = None
    nome = f"{sigla} Membro" if sigla else None
    try:
        sobrando = [r for r in member.roles if CARGO_CLAN.fullmatch(r.name) and r.name != nome]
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


def instalar(bot) -> None:
    """Liga tudo. Chamar dentro do setup_hook."""
    feito = False

    async def ao_mudar(before: discord.Member, after: discord.Member):
        if bot.is_target(after.guild) and before.nick != after.nick:
            await sincronizar(bot, after)

    async def revisar_todos():
        nonlocal feito
        if feito:
            return
        feito = True
        for guild in bot.guilds:
            if not bot.is_target(guild):
                continue
            log.info("Cargos de clan: revisando %s membro(s)", len(guild.members))
            for member in list(guild.members):
                await sincronizar(bot, member)

    bot.add_listener(ao_mudar, "on_member_update")
    bot.add_listener(revisar_todos, "on_ready")
