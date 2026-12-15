from __future__ import annotations

import json
import logging
import os
import re
import time
import unicodedata
from typing import Optional

import discord

from data import BEIGE, FOOTER, GOLD, ROLE_NAMES, SEP

log = logging.getLogger("west")
CLANS_FILE = os.path.join(
    os.getenv("DATA_DIR") or os.getenv("RAILWAY_VOLUME_MOUNT_PATH") or "data", "clans.json"
)


def _read_json(path: str, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        log.warning("Falha ao ler %s: %s", path, exc)
        return default


def _write_json(path: str, data) -> None:
    pasta = os.path.dirname(path)
    if pasta:
        os.makedirs(pasta, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def make_embed(
    title: str,
    description: Optional[str] = None,
    *,
    color: int = GOLD,
    footer: Optional[str] = FOOTER,
    fields: Optional[list[tuple]] = None,
) -> discord.Embed:
    """Cria um embed padronizado para a WEST CENTRAL."""
    embed = discord.Embed(title=title, description=description or "", color=color)
    if footer:
        embed.set_footer(text=footer)
    if fields:
        for item in fields:
            name = item[0]
            value = item[1]
            inline = item[2] if len(item) > 2 else False
            embed.add_field(name=name, value=str(value)[:1024], inline=inline)
    return embed


def clean_name(text: str) -> Optional[str]:
    """Limpa e valida o nome escolhido na verificação (2 a 24 caracteres)."""
    if not text:
        return None
    if re.search(r"(https?://|discord\.gg/|discord\.com/invite/)", text, re.IGNORECASE):
        return None
    limpo = re.sub(r"\s+", " ", text.replace("|", "")).strip()
    if len(limpo) < 2 or len(limpo) > 24:
        return None
    return limpo


def _slug_channel(name: str) -> str:
    """Normaliza nome de canal ignorando emojis, acentos e prefixos antes de '|'."""
    texto = name.split("|")[-1].strip().lower()
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(ch for ch in texto if not unicodedata.combining(ch))
    texto = re.sub(r"[^a-z0-9-]+", "-", texto).strip("-")
    return texto


def get_channel(bot, guild: Optional[discord.Guild], base: str) -> Optional[discord.TextChannel]:
    """Localiza um canal de texto pelo nome-base, sufixo ou slug normalizado (com emojis/acentos)."""
    if guild is None:
        return None
    target = _slug_channel(base)

    for ch in guild.text_channels:
        if ch.name == base or ch.name.endswith(f"{SEP}{base}") or ch.name.endswith(base):
            return ch

    for ch in guild.text_channels:
        if _slug_channel(ch.name) == target:
            return ch

    return None


def get_role(bot, guild: Optional[discord.Guild], key: str) -> Optional[discord.Role]:
    """Localiza um cargo pelo nome mapeado em ROLE_NAMES ou pelo próprio key."""
    if guild is None:
        return None
    expected = ROLE_NAMES.get(key, key).strip().lower()
    for role in guild.roles:
        if role.name.strip().lower() == expected:
            return role
    fallback = key.replace("_", " ").strip().lower()
    for role in guild.roles:
        if role.name.strip().lower() == fallback:
            return role
    return None


async def ensure_clan_role(bot, guild: discord.Guild, sigla: str) -> discord.Role:
    """Obtém ou cria o cargo sem permissões associado a uma sigla de clan."""
    chave = sigla.strip().upper()
    roles_salvos = bot.store.guild(guild.id).setdefault("clan_roles", {})
    role_id = roles_salvos.get(chave)
    role = guild.get_role(int(role_id)) if role_id else None
    if role is None:
        nome = f"Clan • {chave}"
        role = discord.utils.get(guild.roles, name=nome)
        if role is None or role.permissions.value != 0:
            role = await guild.create_role(
                name=nome,
                colour=discord.Colour(0xA0522D),
                permissions=discord.Permissions.none(),
                reason=f"Cargo do clan {chave} — WEST CENTRAL",
            )
        roles_salvos[chave] = role.id
        bot.store.save()
    return role


def is_approver(bot, member: discord.abc.User) -> bool:
    """Verifica se o usuário pode aprovar ou recusar clans e parcerias."""
    if not isinstance(member, discord.Member):
        return False
    if member.guild_permissions.administrator or member.guild_permissions.manage_guild:
        return True
    nomes_cargos = {r.name.strip().lower() for r in member.roles}
    if {"administrador", "admin", "moderador", "mod", "pires"} & nomes_cargos:
        return True
    # O nome de usuário é único; o apelido não é usado porque qualquer um pode mudar
    return member.name.lower() == "renanpires7k"


async def set_nick(
    member: discord.Member,
    sigla: Optional[str] = None,
    nome: Optional[str] = None,
) -> tuple[bool, str]:
    """Define o apelido do membro no formato 'SIGLA | Nome' quando houver sigla."""
    base_nome = clean_name(nome or "") if nome else None
    if not base_nome:
        atual = member.nick or member.display_name or member.name
        if "|" in atual:
            atual = atual.split("|", 1)[1].strip()
        base_nome = clean_name(atual) or member.name[:24]

    if sigla:
        sigla_limpa = re.sub(r"[^A-Za-z0-9_-]", "", sigla.replace("|", "").strip()).upper()[:5]
        nick = f"{sigla_limpa} | {base_nome}"[:32] if sigla_limpa else base_nome[:32]
    else:
        nick = base_nome[:32]

    try:
        await member.edit(nick=nick, reason="Atualização automática de apelido — WEST CENTRAL")
        return True, nick
    except (discord.Forbidden, discord.HTTPException):
        return False, nick


def _load_clans_store() -> dict:
    data = _read_json(CLANS_FILE, default={})
    return data if isinstance(data, dict) else {}


def _save_clans_store(data: dict) -> None:
    _write_json(CLANS_FILE, data)


async def list_clans(bot, guild: Optional[discord.Guild]) -> dict[str, dict]:
    """Retorna os clans registrados para o servidor."""
    store = _load_clans_store()
    guild_key = str(guild.id) if guild else "global"
    clans = store.get(guild_key, {})
    return clans if isinstance(clans, dict) else {}


def register_clan(
    bot,
    guild: Optional[discord.Guild],
    sigla: str,
    nome: str,
    kind: str,
    owner_id: int,
) -> None:
    """Salva ou atualiza um clan aprovado no arquivo JSON."""
    store = _load_clans_store()
    guild_key = str(guild.id) if guild else "global"
    if guild_key not in store or not isinstance(store[guild_key], dict):
        store[guild_key] = {}
    sigla_up = sigla.strip().upper()
    store[guild_key][sigla_up] = {
        "nome": nome.strip(),
        "tipo": kind,
        "owner_id": owner_id,
        "updated_at": int(time.time()),
    }
    _save_clans_store(store)


async def remove_clan(bot, guild: Optional[discord.Guild], sigla: str) -> bool:
    """Remove um clan pela sigla. Retorna True se ele existia."""
    store = _load_clans_store()
    guild_key = str(guild.id) if guild else "global"
    clans = store.get(guild_key)
    if not isinstance(clans, dict):
        return False
    if clans.pop(sigla.strip().upper(), None) is None:
        return False
    _save_clans_store(store)
    return True


async def log_action(
    bot,
    guild: Optional[discord.Guild],
    title: str,
    description: str,
    *,
    color: int = BEIGE,
) -> None:
    """Envia registro para o canal de logs se ele existir."""
    if guild is None:
        return
    channel = get_channel(bot, guild, "logs") or get_channel(bot, guild, "registro")
    if channel is None:
        return
    try:
        await channel.send(
            embed=make_embed(title, description, color=color, footer=f"{FOOTER} • Log"),
            allowed_mentions=discord.AllowedMentions.none(),
        )
    except discord.HTTPException as exc:
        log.warning("Falha ao registrar log no canal %s: %s", channel.name, exc)
