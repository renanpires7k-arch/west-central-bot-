"""Canais em vários idiomas (WEST CENTRAL).

O que este módulo faz:
  • /idiomas criar    → cria cópias em inglês e espanhol dos canais (cada cópia só aparece para quem
                        escolheu aquele idioma) e publica os painéis traduzidos nelas.
  • /idiomas migrar   → passa os canais originais a serem liberados pelo cargo "Português" e dá esse
                        cargo a quem já é Membro (rode uma vez, depois de /idiomas criar).
  • /idiomas canal    → liga/desliga o reenvio traduzido de um canal de avisos.
  • /idiomas listar   → mostra quais canais estão com reenvio ligado.
  • /idiomas desfazer → apaga as cópias e devolve os canais originais ao estado anterior.

O reenvio traduzido (texto + imagens) vale SÓ para canais de avisos (FORWARD_SLUGS). Nos canais de
conversa (chat, mídia, resenha…) cada idioma conversa normalmente na sua própria cópia.
"""
from __future__ import annotations

import asyncio
import io
import logging
import re
import unicodedata

import discord
from discord import app_commands

from data import SEP
from helpers import _slug_channel, get_channel, get_role, log_action
from i18n import FLAG, LANG_ROLE_KEY, LANGS

log = logging.getLogger("west")
REASON = "WEST CENTRAL • canais por idioma"
COPIAS = ("en", "es")  # idiomas das cópias (o original é português)
_IDX = {"en": 0, "es": 1}

# Canais cujas mensagens são reenviadas, traduzidas, para as cópias (chave = nome sem emoji/acento).
# Edite à vontade — ou use /idiomas canal para ligar/desligar sem mexer no código.
FORWARD_SLUGS = {
    "noticias", "avisos-central", "atualizacoes-west", "atualizacoes-servidor", "novidades-central",
    "exposed", "clans-anuncios", "guerra-de-clas", "resultados-da-guerra",
}
# Canais que NÃO ganham cópia (o de verificação é único e fala os 3 idiomas).
EXCLUIR_SLUGS = {"verificar-se"}

# (inglês, espanhol) — nomes de canais conhecidos; os demais são traduzidos automaticamente.
NOMES_CANAIS = {
    "noticias": ("news", "noticias"),
    "avisos-central": ("central-notices", "avisos-central"),
    "regras-west": ("west-rules", "reglas-west"),
    "atualizacoes-west": ("west-updates", "actualizaciones-west"),
    "atualizacoes-servidor": ("server-updates", "actualizaciones-servidor"),
    "novidades-central": ("central-news", "novedades-central"),
    "escolher-cargos": ("choose-roles", "elegir-roles"),
    "escolher-cor": ("choose-color", "elegir-color"),
    "boas-vindas": ("welcome", "bienvenidas"),
    "clan-cargo": ("clan-role", "rol-de-clan"),
    "chat-west": ("west-chat", "chat-west"),
    "conversa-geral": ("general-chat", "conversacion-general"),
    "midia-west": ("west-media", "medios-west"),
    "midias-imagens": ("media-images", "medios-imagenes"),
    "resenha": ("hangout", "charla"),
    "duvidas-west": ("west-questions", "dudas-west"),
    "sugestoes-west": ("west-suggestions", "sugerencias-west"),
    "exposed": ("exposed", "expuestos"),
    "comandos-bot": ("bot-commands", "comandos-bot"),
    "registrar-clan": ("register-clan", "registrar-clan"),
    "clans-anuncios": ("clan-announcements", "anuncios-de-clanes"),
    "lista-de-clans": ("clan-list", "lista-de-clanes"),
    "guerra-de-clas": ("clan-war", "guerra-de-clanes"),
    "resultados-da-guerra": ("war-results", "resultados-de-guerra"),
    "superpulo-cavalo": ("horse-superjump", "supersalto-caballo"),
    "pulo-duplo-cavalo": ("horse-double-jump", "doble-salto-caballo"),
    "pixel-embaixo-do-cavalo": ("pixel-under-horse", "pixel-bajo-caballo"),
    "troca-rapida-armas-pc": ("pc-quick-weapon-swap", "cambio-rapido-armas-pc"),
    "otimizacao-mobile": ("mobile-optimization", "optimizacion-movil"),
    "otimizacao-pc": ("pc-optimization", "optimizacion-pc"),
}
NOMES_CATEGORIAS = {
    "『 CENTRAL DE INFORMAÇÕES 』": ("CENTRAL INFORMATION", "CENTRAL DE INFORMACIÓN"),
    "『 ENTRADA E VERIFICAÇÃO 』": ("ENTRY & VERIFICATION", "ENTRADA Y VERIFICACIÓN"),
    "『 COMUNIDADE WEST 』": ("WEST COMMUNITY", "COMUNIDAD WEST"),
    "『 CLANS E PARCERIAS 』": ("CLANS & PARTNERSHIPS", "CLANES Y ALIANZAS"),
    "『 TÉCNICAS WESTBOUND 』": ("WESTBOUND TECHNIQUES", "TÉCNICAS WESTBOUND"),
}


# ══════════════════════════════════════════════════════════════════════════════
# TRADUÇÃO
# ══════════════════════════════════════════════════════════════════════════════
# Trechos que não devem ser traduzidos: menções, emojis customizados, links, código.
_PROTEGER = re.compile(
    r"(```.*?```|`[^`\n]+`|<a?:\w+:\d+>|<[@#][!&]?\d+>|<t:\d+(?::\w)?>|https?://\S+)", re.S)


def _dividir(texto: str, limite: int) -> list[str]:
    partes: list[str] = []
    atual = ""
    for linha in texto.split("\n"):
        while len(linha) > limite:
            if atual:
                partes.append(atual)
                atual = ""
            partes.append(linha[:limite])
            linha = linha[limite:]
        if atual and len(atual) + 1 + len(linha) > limite:
            partes.append(atual)
            atual = linha
        else:
            atual = f"{atual}\n{linha}" if atual else linha
    if atual:
        partes.append(atual)
    return partes


def _traduzir_sync(texto: str, destino: str) -> str:
    from deep_translator import GoogleTranslator  # import tardio: só é preciso aqui
    return GoogleTranslator(source="auto", target=destino).translate(texto)


async def traduzir(texto: str | None, destino: str) -> str:
    """Traduz para 'en' ou 'es'. Se a tradução falhar, devolve o texto original."""
    if not texto or not texto.strip():
        return texto or ""
    guardados: list[str] = []

    def guardar(m: re.Match) -> str:
        guardados.append(m.group(0))
        return f"§{len(guardados) - 1}§"

    protegido = _PROTEGER.sub(guardar, texto)
    if not re.search(r"[^\W\d_]", protegido):  # só links/emojis/símbolos
        return texto
    saida = []
    for parte in _dividir(protegido, 4500):
        try:
            saida.append(await asyncio.to_thread(_traduzir_sync, parte, destino) or parte)
        except Exception as exc:  # rede, limite do serviço…
            log.warning("Falha ao traduzir para %s: %s", destino, exc)
            saida.append(parte)
    resultado = "\n".join(saida)

    def restaurar(m: re.Match) -> str:
        i = int(m.group(1))
        return guardados[i] if i < len(guardados) else m.group(0)

    return re.sub(r"§\s*(\d+)\s*§", restaurar, resultado)


async def traduzir_embed(embed: discord.Embed, destino: str) -> discord.Embed:
    d = embed.to_dict()
    for campo in ("title", "description"):
        if d.get(campo):
            d[campo] = await traduzir(d[campo], destino)
    for f in d.get("fields", []):
        f["name"] = (await traduzir(f.get("name"), destino))[:256]
        f["value"] = (await traduzir(f.get("value"), destino))[:1024]
    return discord.Embed.from_dict(d)


def _slugify(txt: str) -> str:
    txt = unicodedata.normalize("NFKD", txt.lower())
    txt = "".join(c for c in txt if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", txt).strip("-")


# ══════════════════════════════════════════════════════════════════════════════
# ESTADO E AJUDANTES
# ══════════════════════════════════════════════════════════════════════════════
def _estado(bot, guild: discord.Guild) -> dict:
    e = bot.store.guild(guild.id).setdefault("espelho", {})
    e.setdefault("categorias", {})  # id da categoria original -> {en: id, es: id}
    e.setdefault("canais", {})      # id do canal original -> {en: id, es: id, ativo: bool}
    e.setdefault("paineis", {})     # "base:idioma" -> id da mensagem
    return e


def _ids_copias(estado: dict) -> set[int]:
    ids: set[int] = set()
    for par in estado["categorias"].values():
        ids.update(par.get(l) for l in COPIAS if par.get(l))
    for cfg in estado["canais"].values():
        ids.update(cfg.get(l) for l in COPIAS if cfg.get(l))
    return ids


def _cargos_idioma(bot, guild) -> dict[str, discord.Role | None]:
    return {l: get_role(bot, guild, LANG_ROLE_KEY[l]) for l in LANGS}


def _classificar(bot, guild: discord.Guild, obj) -> str | None:
    """'publico' (todos veem), 'membros' (só verificados) ou None (staff/+18: não ganha cópia)."""
    if obj.permissions_for(guild.default_role).view_channel:
        return "publico"
    for key in ("membro", "lang_pt"):
        role = get_role(bot, guild, key)
        if role is not None and obj.permissions_for(role).view_channel:
            return "membros"
    return None


def _overwrites_idioma(bot, guild, origem, lang: str, tipo: str) -> dict:
    """Permissões da cópia: no lugar de Membro/Português entra o cargo do idioma da cópia."""
    ow = dict(origem.overwrites)
    langs = _cargos_idioma(bot, guild)
    membro = get_role(bot, guild, "membro")
    if tipo == "publico":
        for r in langs.values():
            ow.pop(r, None)
        return ow
    base = (ow.get(langs["pt"]) if langs["pt"] else None) or (ow.get(membro) if membro else None)
    for r in (membro, *langs.values()):
        ow.pop(r, None)
    if base is None:
        base = discord.PermissionOverwrite(view_channel=True, read_message_history=True)
    ow[langs[lang]] = base
    return ow


async def _nome_canal(origem: discord.TextChannel, lang: str) -> str:
    slug = _slug_channel(origem.name)
    par = NOMES_CANAIS.get(slug)
    nome = par[_IDX[lang]] if par else _slugify(await traduzir(slug.replace("-", " "), lang)) or slug
    nome = _slugify(nome)
    if SEP in origem.name:
        prefixo = origem.name.split(SEP)[0]
    elif "|" in origem.name:
        prefixo = origem.name.split("|")[0].strip().strip("-") or "📌"
    else:
        prefixo = "📌"
    # o sufixo -en/-es evita qualquer confusão com os canais originais na busca por nome do bot
    return f"{prefixo}{SEP}{nome}-{lang}"[:100]


async def _nome_categoria(cat: discord.CategoryChannel, lang: str) -> str:
    par = NOMES_CATEGORIAS.get(cat.name)
    if par:
        nome = par[_IDX[lang]]
    else:
        limpo = re.sub(r"[『』]", "", cat.name).strip()
        nome = (await traduzir(limpo, lang)).upper()
    return f"『 {FLAG[lang]} {nome} 』"[:100]


# ══════════════════════════════════════════════════════════════════════════════
# REENVIO TRADUZIDO (só canais de avisos)
# ══════════════════════════════════════════════════════════════════════════════
async def _baixar_imagens(message: discord.Message) -> list[tuple[str, bytes]]:
    limite = message.guild.filesize_limit
    em_embeds = " ".join(filter(None, [e.image.url for e in message.embeds] + [e.thumbnail.url for e in message.embeds]))
    out = []
    for a in message.attachments[:10]:
        if not (a.content_type or "").startswith("image/") or a.size > limite:
            continue
        if a.filename in em_embeds:  # a imagem já aparece dentro do embed copiado
            continue
        try:
            out.append((a.filename, await a.read()))
        except discord.HTTPException:
            log.warning("Não consegui baixar a imagem %s", a.filename)
    return out


async def _enviar_copia(destino, cabecalho, texto, embeds, imagens) -> None:
    corpo = "\n".join(p for p in (cabecalho, texto) if p)
    partes = _dividir(corpo, 1900) if corpo else [None]
    for i, parte in enumerate(partes):
        extra: dict = {}
        if i == len(partes) - 1:
            if embeds:
                extra["embeds"] = embeds[:10]
            if imagens:
                extra["files"] = [discord.File(io.BytesIO(dados), filename=nome) for nome, dados in imagens]
        if parte is None and not extra:
            continue
        await destino.send(parte, allowed_mentions=discord.AllowedMentions.none(), **extra)


async def espelhar_mensagem(bot, message: discord.Message, cfg: dict) -> None:
    guild = message.guild
    embeds_orig = [e for e in message.embeds if e.type == "rich"]
    texto_orig = message.content or ""
    imagens = await _baixar_imagens(message)
    if not (texto_orig.strip() or embeds_orig or imagens):
        return
    proprio = message.author.id == bot.user.id
    for lang in COPIAS:
        destino = guild.get_channel(cfg.get(lang) or 0)
        if destino is None:
            continue
        try:
            texto = await traduzir(texto_orig, lang) if texto_orig.strip() else ""
            embeds = [await traduzir_embed(e, lang) for e in embeds_orig]
            cabecalho = None if proprio else f"**{message.author.display_name}**"
            await _enviar_copia(destino, cabecalho, texto, embeds, imagens)
        except discord.HTTPException as exc:
            log.warning("Não consegui reenviar para %s: %s", destino, exc)


# ══════════════════════════════════════════════════════════════════════════════
# PAINÉIS TRADUZIDOS NAS CÓPIAS
# ══════════════════════════════════════════════════════════════════════════════
async def _publicar_paineis(bot, guild: discord.Guild, estado: dict) -> int:
    from panels import PANELS, get_panel_files  # import tardio (evita importação circular)
    publicados = 0
    for base, label, builder in PANELS:
        if _slugify(base) in EXCLUIR_SLUGS:
            continue
        origem = get_channel(bot, guild, base)
        cfg = estado["canais"].get(str(origem.id)) if origem else None
        if not cfg:
            continue
        for lang in COPIAS:
            chave = f"{base}:{lang}"
            destino = guild.get_channel(cfg.get(lang) or 0)
            if destino is None:
                continue
            existente = estado["paineis"].get(chave)
            if existente:
                try:
                    await destino.fetch_message(existente)
                    continue
                except discord.NotFound:
                    pass
            embed, view = builder(bot, guild)
            embed = await traduzir_embed(embed, lang)
            kwargs: dict = {"embed": embed}
            if view is not None:
                kwargs["view"] = view
            arquivos = get_panel_files(base)
            if arquivos:
                kwargs["files"] = arquivos
            try:
                msg = await destino.send(**kwargs)
            except discord.HTTPException as exc:
                log.warning("Painel %s/%s não publicado: %s", base, lang, exc)
                continue
            estado["paineis"][chave] = msg.id
            bot.store.save()
            publicados += 1
    return publicados


# ══════════════════════════════════════════════════════════════════════════════
# COMANDOS
# ══════════════════════════════════════════════════════════════════════════════
async def _trocar_cargo(obj, de: discord.Role, para: discord.Role) -> bool:
    """Troca o cargo 'de' pelo 'para' nas permissões do canal/categoria (só se 'de' libera a visão)."""
    ow = dict(obj.overwrites)
    atual = ow.get(de)
    if atual is None or not atual.view_channel:
        return False
    ow.pop(de)
    ow.setdefault(para, atual)
    await obj.edit(overwrites=ow, reason=REASON)
    return True


def instalar(bot) -> None:
    grupo = app_commands.Group(
        name="idiomas", description="Canais em português, inglês e espanhol", guild_only=True,
        default_permissions=discord.Permissions(administrator=True),
    )

    def _admin(interaction: discord.Interaction) -> bool:
        return interaction.user.guild_permissions.administrator

    @grupo.command(name="criar", description="Cria as cópias em inglês e espanhol dos canais.")
    @app_commands.describe(copiar_antigas="Quantas mensagens recentes dos canais de avisos copiar (0 = nenhuma)")
    async def criar(interaction: discord.Interaction, copiar_antigas: app_commands.Range[int, 0, 25] = 0):
        if not _admin(interaction):
            return await interaction.response.send_message("Apenas administradores.", ephemeral=True)
        guild = interaction.guild
        langs = _cargos_idioma(bot, guild)
        if any(r is None for r in langs.values()):
            return await interaction.response.send_message(
                "❌ Os cargos **Português**, **English** e **Español** ainda não existem. "
                "Use `/west setup` (ou aguarde o bot reiniciar) e tente de novo.", ephemeral=True)
        await interaction.response.defer(ephemeral=True, thinking=True)

        estado = _estado(bot, guild)
        falhas: list[str] = []
        novos = 0
        async with bot.setup_locks[guild.id]:
            copias = _ids_copias(estado)
            grupos = [(c, c.text_channels) for c in guild.categories if c.id not in copias]
            grupos.append((None, [c for c in guild.text_channels if c.category is None]))
            for cat, canais in grupos:
                if cat is not None and _classificar(bot, guild, cat) is None:
                    continue  # categoria só da staff
                elegiveis = []
                for ch in canais:
                    if ch.id in copias or _slug_channel(ch.name) in EXCLUIR_SLUGS:
                        continue
                    tipo = _classificar(bot, guild, ch)
                    if tipo is not None:
                        elegiveis.append((ch, tipo))
                if not elegiveis:
                    continue
                for lang in COPIAS:
                    cat_dest = None
                    if cat is not None:
                        par = estado["categorias"].setdefault(str(cat.id), {})
                        cat_dest = guild.get_channel(par.get(lang) or 0)
                        if cat_dest is None:
                            try:
                                cat_dest = await guild.create_category(
                                    await _nome_categoria(cat, lang),
                                    overwrites=_overwrites_idioma(bot, guild, cat, lang, _classificar(bot, guild, cat)),
                                    reason=REASON)
                            except discord.HTTPException as exc:
                                falhas.append(f"categoria {cat.name} ({lang}): {exc.status}")
                                continue
                            par[lang] = cat_dest.id
                            bot.store.save()
                            await asyncio.sleep(0.6)
                    for ch, tipo in elegiveis:
                        cfg = estado["canais"].setdefault(
                            str(ch.id), {"ativo": _slug_channel(ch.name) in FORWARD_SLUGS})
                        if guild.get_channel(cfg.get(lang) or 0) is not None:
                            continue
                        try:
                            topico = await traduzir(ch.topic, lang) if ch.topic else None
                            dest = await guild.create_text_channel(
                                await _nome_canal(ch, lang), category=cat_dest,
                                topic=(topico or None) and topico[:1024],
                                overwrites=_overwrites_idioma(bot, guild, ch, lang, tipo),
                                nsfw=ch.nsfw, slowmode_delay=ch.slowmode_delay, reason=REASON)
                        except discord.HTTPException as exc:
                            falhas.append(f"#{ch.name} ({lang}): {exc.status}")
                            continue
                        cfg[lang] = dest.id
                        bot.store.save()
                        novos += 1
                        await asyncio.sleep(0.6)

            paineis = await _publicar_paineis(bot, guild, estado)

            copiadas = 0
            if copiar_antigas:
                for src_id, cfg in estado["canais"].items():
                    origem = guild.get_channel(int(src_id))
                    if origem is None or not cfg.get("ativo"):
                        continue
                    recentes = [m async for m in origem.history(limit=copiar_antigas)]
                    for msg in reversed(recentes):
                        if msg.author.bot and msg.author.id != bot.user.id:
                            continue
                        if msg.type not in (discord.MessageType.default, discord.MessageType.reply):
                            continue
                        await espelhar_mensagem(bot, msg, cfg)
                        copiadas += 1

        linhas = [f"✅ **{novos}** canal(is) novo(s) criado(s) • **{paineis}** painel(is) traduzido(s) publicado(s)"]
        if copiar_antigas:
            linhas.append(f"📨 {copiadas} mensagem(ns) antiga(s) copiada(s)")
        if falhas:
            linhas.append("⚠️ Falhas: " + "; ".join(falhas[:8]))
        linhas.append("\n**Próximo passo:** rode `/idiomas migrar` para o Português passar a funcionar como idioma "
                      "dos canais originais e os membros atuais receberem o cargo **Português**.")
        await log_action(bot, guild, "🌐 Canais por idioma", f"{interaction.user.mention} criou as cópias: {novos} canal(is).")
        await interaction.followup.send("\n".join(linhas), ephemeral=True)

    @grupo.command(name="migrar", description="Canais originais passam a usar o cargo Português; membros atuais recebem o cargo.")
    @app_commands.describe(confirmar="Digite CONFIRMAR para executar")
    async def migrar(interaction: discord.Interaction, confirmar: str):
        if not _admin(interaction):
            return await interaction.response.send_message("Apenas administradores.", ephemeral=True)
        if confirmar.strip().upper() != "CONFIRMAR":
            return await interaction.response.send_message(
                "⚠️ Para confirmar, preencha `confirmar` com **CONFIRMAR**.", ephemeral=True)
        guild = interaction.guild
        membro, pt = get_role(bot, guild, "membro"), get_role(bot, guild, "lang_pt")
        langs = _cargos_idioma(bot, guild)
        if membro is None or pt is None:
            return await interaction.response.send_message("❌ Cargos **Membro**/**Português** não encontrados.", ephemeral=True)
        await interaction.response.defer(ephemeral=True, thinking=True)
        estado = _estado(bot, guild)
        copias = _ids_copias(estado)

        # 1) primeiro os membros (para ninguém perder acesso durante a troca)
        com_cargo = falhas = 0
        for m in guild.members:
            if m.bot or membro not in m.roles or any(r and r in m.roles for r in langs.values()):
                continue
            try:
                await m.add_roles(pt, reason=REASON)
                com_cargo += 1
                await asyncio.sleep(0.35)
            except discord.HTTPException:
                falhas += 1

        # 2) depois os canais/categorias originais
        trocados = 0
        alvos = [c for c in guild.categories if c.id not in copias] + [c for c in guild.text_channels if c.id not in copias]
        for obj in alvos:
            try:
                if await _trocar_cargo(obj, membro, pt):
                    trocados += 1
                    await asyncio.sleep(0.5)
            except discord.HTTPException as exc:
                log.warning("Não consegui migrar %s: %s", obj, exc)
                falhas += 1
        await log_action(bot, guild, "🌐 Migração para idiomas",
                         f"{interaction.user.mention}: {com_cargo} membro(s) receberam **Português**, {trocados} canal(is)/categoria(s) migrado(s).")
        await interaction.followup.send(
            f"✅ **{com_cargo}** membro(s) receberam o cargo **Português** • **{trocados}** canal(is)/categoria(s) migrado(s)"
            + (f" • ⚠️ {falhas} falha(s)" if falhas else ""), ephemeral=True)

    @grupo.command(name="canal", description="Liga/desliga o reenvio traduzido de um canal de avisos.")
    @app_commands.describe(canal="Canal original (em português)", ativo="Ligar (padrão) ou desligar o reenvio")
    async def canal_cmd(interaction: discord.Interaction, canal: discord.TextChannel, ativo: bool = True):
        if not _admin(interaction):
            return await interaction.response.send_message("Apenas administradores.", ephemeral=True)
        cfg = _estado(bot, interaction.guild)["canais"].get(str(canal.id))
        if cfg is None:
            return await interaction.response.send_message(
                f"{canal.mention} não tem cópias. Escolha o canal **original** (ou rode `/idiomas criar`).", ephemeral=True)
        cfg["ativo"] = ativo
        bot.store.save()
        await interaction.response.send_message(
            f"{'✅ Reenvio traduzido ligado' if ativo else '⏹ Reenvio desligado'} em {canal.mention}.", ephemeral=True)

    @grupo.command(name="listar", description="Mostra os canais e se o reenvio traduzido está ligado.")
    async def listar(interaction: discord.Interaction):
        if not _admin(interaction):
            return await interaction.response.send_message("Apenas administradores.", ephemeral=True)
        estado = _estado(bot, interaction.guild)
        linhas = []
        for src_id, cfg in estado["canais"].items():
            ch = interaction.guild.get_channel(int(src_id))
            if ch is not None:
                linhas.append(f"{'📨' if cfg.get('ativo') else '💬'} {ch.mention}")
        texto = "\n".join(linhas) or "Nenhuma cópia criada ainda. Use `/idiomas criar`."
        await interaction.response.send_message(
            f"📨 = reenvia traduzido • 💬 = conversa livre em cada idioma\n\n{texto}"[:1900], ephemeral=True)

    @grupo.command(name="desfazer", description="Apaga as cópias e devolve os canais originais ao estado anterior.")
    @app_commands.describe(confirmar="Digite CONFIRMAR para executar")
    async def desfazer(interaction: discord.Interaction, confirmar: str):
        if not _admin(interaction):
            return await interaction.response.send_message("Apenas administradores.", ephemeral=True)
        if confirmar.strip().upper() != "CONFIRMAR":
            return await interaction.response.send_message(
                "⚠️ Para confirmar, preencha `confirmar` com **CONFIRMAR**.", ephemeral=True)
        guild = interaction.guild
        await interaction.response.defer(ephemeral=True, thinking=True)
        estado = _estado(bot, guild)
        apagados = 0
        for id_ in _ids_copias(estado):
            obj = guild.get_channel(id_)
            if obj is not None:
                try:
                    await obj.delete(reason=REASON)
                    apagados += 1
                    await asyncio.sleep(0.5)
                except discord.HTTPException:
                    pass
        membro, pt = get_role(bot, guild, "membro"), get_role(bot, guild, "lang_pt")
        revertidos = 0
        if membro and pt:
            for obj in list(guild.categories) + list(guild.text_channels):
                try:
                    if await _trocar_cargo(obj, pt, membro):
                        revertidos += 1
                        await asyncio.sleep(0.5)
                except discord.HTTPException:
                    pass
        bot.store.guild(guild.id)["espelho"] = {}
        bot.store.save()
        await interaction.followup.send(
            f"🗑 {apagados} canal(is)/categoria(s) apagado(s) • {revertidos} original(is) devolvido(s) ao cargo **Membro**.",
            ephemeral=True)

    bot.tree.add_command(grupo)

    # ── Reenvio: só canais marcados como "ativo" ─────────────────────────────
    async def ao_receber(message: discord.Message) -> None:
        if message.guild is None or not bot.is_target(message.guild):
            return
        if message.author.bot and message.author.id != bot.user.id:
            return
        if message.type not in (discord.MessageType.default, discord.MessageType.reply):
            return
        cfg = bot.store.guild(message.guild.id).get("espelho", {}).get("canais", {}).get(str(message.channel.id))
        if not cfg or not cfg.get("ativo"):
            return
        try:
            await espelhar_mensagem(bot, message, cfg)
        except Exception:
            log.exception("Erro ao reenviar mensagem traduzida")

    bot.add_listener(ao_receber, "on_message")

    # ── Cargo de idioma só vale para quem é Membro ───────────────────────────
    async def guarda_idioma(before: discord.Member, after: discord.Member) -> None:
        if not bot.is_target(after.guild) or before.roles == after.roles:
            return
        membro = get_role(bot, after.guild, "membro")
        if membro is None or membro in after.roles:
            return
        soltos = [r for r in _cargos_idioma(bot, after.guild).values() if r and r in after.roles]
        if soltos:
            try:
                await after.remove_roles(*soltos, reason="Cargo de idioma sem estar verificado")
            except discord.HTTPException:
                pass

    bot.add_listener(guarda_idioma, "on_member_update")
