"""Funções auxiliares usadas por todos os módulos."""
from __future__ import annotations

import logging
import re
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


# ── Apelidos (SIGLA | Nome) e lista de clans ─────────────────────────────────
LISTA_RE = re.compile(r"^(⚜|🤝) \*\*\[([^\]]{1,5})\] (.+?)\*\*")
PREFIX_RE = re.compile(r"^[^\s|]{1,5} \| ")
INVITE_TEXT = re.compile(r"discord\.gg|discord(?:app)?\.com/invite", re.IGNORECASE)


def clean_name(text: str) -> str:
    """Limpa o nome digitado na verificação. Devolve '' se for inválido."""
    text = text.replace("|", " ")  # impede fingir o formato "SIGLA | Nome"
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) < 2 or INVITE_TEXT.search(text):
        return ""
    return text[:24]


def strip_prefix(name: str) -> str:
    return PREFIX_RE.sub("", name).strip()


def make_nick(sigla: Optional[str], nome: str) -> str:
    nome = nome.strip()
    if not sigla:
        return nome[:32]
    return f"{sigla} | {nome}"[:32]  # o Discord limita apelidos a 32 caracteres


async def set_nick(member: discord.Member, sigla: Optional[str], nome: Optional[str] = None) -> tuple[bool, str]:
    """Define o apelido como 'SIGLA | Nome'. Sem nome, usa o apelido atual sem o prefixo antigo."""
    base = nome if nome is not None else strip_prefix(member.display_name)
    nick = make_nick(sigla, base or member.name)
    try:
        await member.edit(nick=nick, reason="Apelido padrão — WEST CENTRAL")
        return True, nick
    except discord.HTTPException:  # dono do servidor ou cargo acima do bot
        return False, nick


async def list_clans(bot, guild: discord.Guild) -> dict:
    """Clans e parceiros disponíveis {SIGLA: {nome, tipo, uid}}. Se a memória estiver vazia, reconstrói pelo canal lista-de-clans."""
    clans = bot.store.guild(guild.id)["clans"]
    if not clans:
        canal = get_channel(bot, guild, "lista-de-clans")
        if canal is not None:
            try:
                async for m in canal.history(limit=200):
                    mt = LISTA_RE.match(m.content) if m.author.id == bot.user.id else None
                    if mt:
                        clans.setdefault(mt.group(2).upper(), {
                            "nome": mt.group(3), "tipo": "partner" if mt.group(1) == "🤝" else "clan", "uid": 0})
            except discord.HTTPException:
                pass
            if clans:
                bot.store.save()
    return dict(clans)


def register_clan(bot, guild: discord.Guild, sigla: str, nome: str, tipo: str, uid: int) -> None:
    bot.store.guild(guild.id)["clans"][sigla.upper()] = {"nome": nome, "tipo": tipo, "uid": uid}
    bot.store.save()


async def remove_clan(bot, guild: discord.Guild, sigla: str) -> bool:
    """Tira o clan das opções e apaga a linha dele no lista-de-clans."""
    sigla = sigla.strip().upper()
    existia = bot.store.guild(guild.id)["clans"].pop(sigla, None) is not None
    bot.store.save()
    canal = get_channel(bot, guild, "lista-de-clans")
    if canal is not None:
        try:
            async for m in canal.history(limit=200):
                mt = LISTA_RE.match(m.content) if m.author.id == bot.user.id else None
                if mt and mt.group(2).upper() == sigla:
                    await m.delete()
                    existia = True
        except discord.HTTPException:
            pass
    return existia
