"""Criação automática (e idempotente) de cargos, categorias, canais, permissões e painéis."""
from __future__ import annotations

import logging

import discord

from data import ALL_ROLE_DEFS, CATEGORIES, GREEN, SEP, STAFF_KEYS
from helpers import get_channel, get_role, log_action, make_embed
from panels import PANELS, footer_for, get_panel_files

log = logging.getLogger("west")

REASON = "WEST CENTRAL • configuração automática"


# ── Permissões dos canais ────────────────────────────────────────────────────
def build_overwrites(guild: discord.Guild, kind: str, roles: dict) -> dict:
    PO = discord.PermissionOverwrite
    everyone, membro = guild.default_role, roles["membro"]
    staff = [roles[k] for k in STAFF_KEYS]

    no_send = dict(
        send_messages=False, send_messages_in_threads=False,
        create_public_threads=False, create_private_threads=False, add_reactions=False,
    )
    staff_full = dict(
        view_channel=True, read_message_history=True, send_messages=True, send_messages_in_threads=True,
        add_reactions=True, embed_links=True, attach_files=True,
    )
    member_chat = dict(
        view_channel=True, read_message_history=True, send_messages=True, send_messages_in_threads=True,
        create_public_threads=True, add_reactions=True, embed_links=True, attach_files=True,
        use_external_emojis=True, mention_everyone=False,
    )

    ow: dict = {}
    if kind == "rules":  # todos veem, ninguém escreve
        ow[everyone] = PO(view_channel=True, read_message_history=True, **no_send)
    elif kind == "verify":  # novatos veem; depois de verificado o canal some
        ow[everyone] = PO(view_channel=True, read_message_history=True, **no_send)
        ow[membro] = PO(view_channel=False)
    elif kind == "member_ro":  # só membros (idioma Português), somente leitura
        ow[everyone] = PO(view_channel=False, **no_send)
        ow[roles["lang_pt"]] = PO(view_channel=True, read_message_history=True, add_reactions=True)
    elif kind == "member_chat":  # só membros (idioma Português), podem conversar
        ow[everyone] = PO(view_channel=False)
        ow[roles["lang_pt"]] = PO(**member_chat)
    elif kind == "adult_chat":  # só membros com cargo +18 e staff
        ow[everyone] = PO(view_channel=False)
        ow[membro] = PO(view_channel=False)
        ow[roles["adulto"]] = PO(**member_chat)
    elif kind == "staff":  # só staff
        ow[everyone] = PO(view_channel=False)
    else:
        raise ValueError(f"tipo de permissão desconhecido: {kind}")

    for role in staff:
        ow[role] = PO(**staff_full)
    return ow


# ── Cargos ───────────────────────────────────────────────────────────────────
async def ensure_roles(bot, guild: discord.Guild, report: list[str]) -> dict:
    roles: dict[str, discord.Role] = {}
    created: list[discord.Role] = []
    for d in ALL_ROLE_DEFS:
        role = get_role(bot, guild, d["key"])
        if role is None:
            role = await guild.create_role(
                name=d["name"], colour=discord.Colour(d["color"]), permissions=d["perms"],
                hoist=d["hoist"], mentionable=d["mentionable"], reason=REASON,
            )
            bot.store.guild(guild.id)["roles"][d["key"]] = role.id
            created.append(role)
            log.info("Cargo criado: %s", role.name)
        roles[d["key"]] = role
    bot.store.save()
    if created:
        report.append(f"🎭 {len(created)} cargo(s) criado(s)")
        await reorder_roles(guild, roles, report)
    return roles


async def reorder_roles(guild: discord.Guild, roles: dict, report: list[str]) -> None:
    """Organiza a hierarquia logo abaixo do cargo do bot (ordem definida em data.py)."""
    top = guild.me.top_role
    ordenados = [roles[d["key"]] for d in ALL_ROLE_DEFS]
    movíveis = [r for r in ordenados if not r.managed and r < top]
    if len(movíveis) > top.position - 1:
        report.append("⚠️ Não consegui organizar a hierarquia: suba o cargo do bot para o topo e use `/west setup`.")
        return
    posicao = top.position - 1
    positions = {}
    for role in movíveis:
        positions[role] = posicao
        posicao -= 1
    try:
        await guild.edit_role_positions(positions=positions, reason=REASON)
        report.append("📶 Hierarquia de cargos organizada")
    except discord.HTTPException as exc:
        report.append(f"⚠️ Não consegui organizar a hierarquia ({exc.status}). Suba o cargo do bot para o topo.")


# ── Categorias e canais ──────────────────────────────────────────────────────
async def ensure_channels(bot, guild: discord.Guild, roles: dict, report: list[str]) -> int:
    novos = 0
    for cat in CATEGORIES:
        categoria = discord.utils.get(guild.categories, name=cat["name"])
        if categoria is None:
            categoria = await guild.create_category(
                cat["name"], overwrites=build_overwrites(guild, cat["kind"], roles), reason=REASON)
            log.info("Categoria criada: %s", cat["name"])
        for channel_def in cat["channels"]:
            base, emoji, kind, topic, *custom_name = channel_def
            channel_name = custom_name[0] if custom_name else f"{emoji}{SEP}{base}"
            canal = get_channel(bot, guild, base)
            overwrites = build_overwrites(guild, kind, roles)
            if canal is None:
                canal = await guild.create_text_channel(
                    channel_name, category=categoria, topic=topic, overwrites=overwrites,
                    nsfw=(kind == "adult_chat"), reason=REASON)
                novos += 1
                log.info("Canal criado: %s", canal.name)
            elif kind == "adult_chat":
                updates = {}
                if canal.name != channel_name:
                    updates["name"] = channel_name
                if canal.topic != topic:
                    updates["topic"] = topic
                if canal.category_id != categoria.id:
                    updates["category"] = categoria
                if canal.overwrites != overwrites:
                    updates["overwrites"] = overwrites
                if not canal.nsfw:
                    updates["nsfw"] = True
                if updates:
                    await canal.edit(reason=REASON, **updates)
                    report.append("🔞 Canal Conversa liberada configurado como +18 e restrito ao cargo +18")
            bot.store.guild(guild.id)["channels"][base] = canal.id
    bot.store.save()
    if novos:
        report.append(f"💬 {novos} canal(is) criado(s)")
    return novos


# ── Painéis (mensagens iniciais) ─────────────────────────────────────────────
async def _old_panels(bot, guild, channel: discord.TextChannel, label: str, rodape: str) -> list[discord.Message]:
    """Acha os painéis antigos DO BOT (pelo id salvo ou pelo rodapé)."""
    saved = bot.store.guild(guild.id)["messages"].get(label)
    antigos = {}
    if saved:
        try:
            msg = await channel.fetch_message(saved)
            antigos[msg.id] = msg
        except discord.NotFound:
            pass
    alvos = {rodape, footer_for(label)}
    async for msg in channel.history(limit=100):
        if msg.author.id == bot.user.id and msg.embeds and msg.embeds[0].footer.text in alvos:
            antigos[msg.id] = msg
    return list(antigos.values())


def _botoes(linhas) -> list:
    """Resume botões e menus, para comparar o painel publicado com o novo."""
    itens = []
    for linha in linhas:
        for c in linha.get("components", []):
            itens.append((
                c.get("custom_id"), c.get("label"), c.get("placeholder"),
                [(o["value"], o["label"]) for o in c.get("options", [])],
            ))
    return itens


def _igual(msg: discord.Message, embed: discord.Embed, view, arquivos) -> bool:
    antigo = msg.embeds[0]

    def resumo(e: discord.Embed):
        return (
            (e.title or "").strip(), (e.description or "").strip(), e.footer.text,
            e.colour.value if e.colour else None,
            [(f.name, f.value) for f in e.fields],
        )

    return (
        resumo(antigo) == resumo(embed)
        and _botoes(c.to_dict() for c in msg.components) == _botoes(view.to_components() if view else [])
        and sorted(a.filename for a in msg.attachments) == sorted(f.filename for f in arquivos)
    )


async def ensure_panels(bot, guild: discord.Guild, report: list[str]) -> None:
    publicados = 0
    for base, label, builder in PANELS:
        canal = get_channel(bot, guild, base)
        if canal is None:
            report.append(f"⚠️ Canal `{base}` não encontrado — painel **{label}** não publicado")
            continue
        embed, view = builder(bot, guild)
        antigos = await _old_panels(bot, guild, canal, label, embed.footer.text)
        arquivos = get_panel_files(base)
        atual = next((m for m in antigos if m.embeds and _igual(m, embed, view, arquivos)), None)
        if atual is not None:  # nada mudou: deixa a mensagem como está
            for arquivo in arquivos:
                arquivo.close()
            bot.store.guild(guild.id)["messages"][label] = atual.id
            continue
        kwargs = {"embed": embed}
        if view is not None:
            kwargs["view"] = view
        if arquivos:
            kwargs["files"] = arquivos
        # envia o novo primeiro: se o envio falhar, o antigo continua lá
        msg = await canal.send(**kwargs)
        publicados += 1
        bot.store.guild(guild.id)["messages"][label] = msg.id
        bot.store.save()
        for antigo in antigos:
            try:
                await antigo.delete()
            except discord.HTTPException as exc:
                log.warning("Não consegui apagar o painel antigo em %s: %s", canal.name, exc)
    bot.store.save()
    if publicados:
        report.append(f"📨 {publicados} painel(is) publicado(s)")


# ── Orquestrador ─────────────────────────────────────────────────────────────
async def run_setup(bot, guild: discord.Guild, refresh: bool = False) -> list[str]:
    async with bot.setup_locks[guild.id]:
        report: list[str] = []
        if not guild.me.guild_permissions.administrator:
            report.append("⚠️ O bot não tem permissão de **Administrador**; algumas etapas podem falhar.")
        primeira_vez = not bot.store.guild(guild.id)["setup_done"]
        roles = await ensure_roles(bot, guild, report)
        await ensure_channels(bot, guild, roles, report)
        await ensure_panels(bot, guild, report)
        bot.store.guild(guild.id)["setup_done"] = True
        bot.store.save()
        if primeira_vez or any(not r.startswith(("⚠️", "📨")) for r in report):
            await log_action(
                bot, guild,
                "🤠 Configuração inicial concluída" if primeira_vez else "🔧 Configuração verificada",
                "\n".join(report) or "Tudo já estava no lugar.", color=GREEN,
            )
        return report
