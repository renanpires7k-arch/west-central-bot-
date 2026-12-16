"""Botões, menus e formulários (verificação, cargos, cores, clans e parcerias)."""
from __future__ import annotations

import logging
import re
import time
from typing import Optional

import discord
from discord import ui

from data import (
    BEIGE, BROWN, COLOR_KEYS, COLORS, GENDER_KEYS, GOLD, GREEN, GROUP_ROW, LANG_KEYS, RED,
    ROLE_BUTTONS, ROLE_NAMES,
)
from helpers import (
    clean_name, ensure_clan_role, get_channel, get_channel_lang, get_role, is_approver, list_clans,
    log_action, make_embed, register_clan, set_nick, update_clan_message_ids, update_clan_registration,
)
from i18n import FLAG, LANG_NAMES, LANG_ROLE_KEY, LANGS, t

log = logging.getLogger("west")

COOLDOWNS: dict[tuple[str, int], float] = {}
PROCESSING: set[int] = set()  # mensagens de aprovação sendo processadas agora


async def reply(interaction: discord.Interaction, *, content=None, embed=None) -> None:
    """Resposta efêmera, funcione ou não como primeira resposta da interação."""
    kwargs: dict = {"ephemeral": True}
    if content is not None:
        kwargs["content"] = content
    if embed is not None:
        kwargs["embed"] = embed
    if interaction.response.is_done():
        await interaction.followup.send(**kwargs)
    else:
        await interaction.response.send_message(**kwargs)


def clean_sigla(text: str) -> Optional[str]:
    """Valida e formata sigla de 1 a 5 caracteres (sem espaços nem '|')."""
    sigla = re.sub(r"[^A-Za-z0-9_-]", "", text.replace("|", "").strip()).upper()
    if not sigla or len(sigla) > 5:
        return None
    return sigla


def cooldown_left(kind: str, user_id: int) -> int:
    return max(0, int(COOLDOWNS.get((kind, user_id), 0) - time.time()))


def error_embed(text: str, lang: str = "pt") -> discord.Embed:
    return make_embed(t(lang, "err_title"), text, color=RED)


# ══════════════════════════════════════════════════════════════════════════════
# VERIFICAÇÃO
# ══════════════════════════════════════════════════════════════════════════════
async def post_welcome(bot, member: discord.Member, sigla: Optional[str] = None, lang: str = "pt") -> None:
    guild = member.guild
    channel = get_channel_lang(bot, guild, "boas-vindas", lang)
    if channel is None:
        return
    cargos = get_channel_lang(bot, guild, "escolher-cargos", lang)
    cores = get_channel_lang(bot, guild, "escolher-cor", lang)
    chat = get_channel_lang(bot, guild, "chat-west", lang)
    regras = get_channel_lang(bot, guild, "regras-west", lang)
    linhas = [t(lang, "welcome_hello", mention=member.mention)]
    if sigla:
        linhas.append(t(lang, "welcome_clan", sigla=sigla))
    if cargos and cores:
        linhas.append(t(lang, "welcome_roles", cargos=cargos.mention, cores=cores.mention))
    if chat:
        linhas.append(t(lang, "welcome_chat", chat=chat.mention))
    if regras:
        linhas.append(t(lang, "welcome_rules", regras=regras.mention))
    embed = make_embed(t(lang, "welcome_title"), "\n".join(linhas), color=GOLD)
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.add_field(name=t(lang, "welcome_house"), value=f"{guild.member_count}", inline=True)
    try:
        await channel.send(
            content=member.mention, embed=embed,
            allowed_mentions=discord.AllowedMentions(users=[member]),
        )
    except discord.HTTPException as exc:
        log.warning("Falha ao enviar boas-vindas: %s", exc)


async def finish_verification(
    interaction: discord.Interaction, nome: str, sigla: Optional[str], lang: str = "pt",
) -> None:
    """Última etapa: cargos Membro + idioma, apelido (SIGLA | Nome), boas-vindas e registro."""
    bot, guild, member = interaction.client, interaction.guild, interaction.user
    if not interaction.response.is_done():
        await interaction.response.defer(ephemeral=True)

    async def done(embed: discord.Embed) -> None:
        await interaction.followup.send(embed=embed, ephemeral=True)

    membro = get_role(bot, guild, "membro")
    if membro is None:
        return await done(error_embed(t(lang, "err_member_role"), lang))
    if membro in member.roles:
        return await done(make_embed(t(lang, "already_title"), t(lang, "already_body"), color=GREEN))
    cargo_idioma = get_role(bot, guild, LANG_ROLE_KEY[lang])
    try:
        # Membro e idioma entram juntos: o cargo de idioma só vale para quem é Membro.
        novos = [membro] + ([cargo_idioma] if cargo_idioma else [])
        await member.add_roles(*novos, reason="Verificação — WEST CENTRAL")
    except discord.Forbidden:
        return await done(error_embed(t(lang, "err_give_role"), lang))

    ok, nick = await set_nick(member, sigla, nome)
    cargos = get_channel_lang(bot, guild, "escolher-cargos", lang)
    cores = get_channel_lang(bot, guild, "escolher-cor", lang)
    linhas = [t(lang, "done_body")]
    linhas.append(t(lang, "done_nick", nick=nick) if ok else t(lang, "done_nick_fail", nick=nick))
    if cargos and cores:
        linhas.append(t(lang, "done_next", cargos=cargos.mention, cores=cores.mention))
    await done(make_embed(t(lang, "done_title"), "\n".join(linhas), color=GREEN))
    await post_welcome(bot, member, sigla, lang)
    await log_action(
        bot, guild, "✅ Membro verificado",
        f"{member.mention} (`{member}`) se verificou como **{nick}** • idioma **{LANG_NAMES[lang]}**"
        + (f" • clan **{sigla}**" if sigla else " • sem clan") + ".",
        color=GREEN)


class ClanPick(ui.Select):
    def __init__(self, items: list, index: int, total: int, lang: str = "pt"):
        options = [
            discord.SelectOption(
                label=f"[{sig}] {info['nome']}"[:100], value=sig,
                description=t(lang, "clan_partner") if info.get("tipo") == "partner" else t(lang, "clan_registered"),
                emoji="🤝" if info.get("tipo") == "partner" else "🏰")
            for sig, info in items
        ]
        sufixo = f" ({index + 1}/{total})" if total > 1 else ""
        super().__init__(placeholder=t(lang, "clan_placeholder", sufixo=sufixo), options=options, row=index)
        self.lang = lang

    async def callback(self, interaction: discord.Interaction):
        await finish_verification(interaction, self.view.nome, self.values[0], self.lang)


class VerifyClanView(ui.View):
    """Segunda etapa da verificação: escolher o clan (ou dizer que não tem)."""

    def __init__(self, nome: str, clans: dict, lang: str = "pt"):
        super().__init__(timeout=600)
        self.nome = nome
        self.lang = lang
        itens = sorted(clans.items())[:100]  # 4 menus x 25 opções
        grupos = [itens[i:i + 25] for i in range(0, len(itens), 25)]
        for i, grupo in enumerate(grupos):
            self.add_item(ClanPick(grupo, i, len(grupos), lang))
        botao = ui.Button(label=t(lang, "clan_none"), emoji="🚫", style=discord.ButtonStyle.secondary, row=4)
        botao.callback = self._sem_clan
        self.add_item(botao)

    async def _sem_clan(self, interaction: discord.Interaction):
        await finish_verification(interaction, self.nome, None, self.lang)


class VerifyModal(ui.Modal):
    def __init__(self, lang: str = "pt"):
        super().__init__(title=t(lang, "modal_title"))
        self.lang = lang
        self.nome = ui.TextInput(
            label=t(lang, "modal_name_label"), placeholder=t(lang, "modal_name_ph"), min_length=2, max_length=24)
        self.sigla = ui.TextInput(
            label=t(lang, "modal_tag_label"), placeholder=t(lang, "modal_tag_ph"),
            min_length=0, max_length=5, required=False)
        self.add_item(self.nome)
        self.add_item(self.sigla)

    async def on_submit(self, interaction: discord.Interaction):
        lang = self.lang
        nome = clean_name(self.nome.value)
        if not nome:
            return await reply(interaction, embed=error_embed(t(lang, "err_name"), lang))

        sigla_texto = self.sigla.value.strip()
        sigla_informada: Optional[str] = None
        if sigla_texto:
            sigla_informada = clean_sigla(sigla_texto)
            if not sigla_informada:
                return await reply(interaction, embed=error_embed(t(lang, "err_tag"), lang))

        await interaction.response.defer(ephemeral=True)
        if sigla_informada:
            return await finish_verification(interaction, nome, sigla_informada, lang)

        clans = await list_clans(interaction.client, interaction.guild)
        removidos = interaction.client.store.guild(interaction.guild.id).get("removed_clans", [])
        clans = {sigla: info for sigla, info in clans.items() if sigla not in removidos}
        if not clans:  # ainda não há clans no servidor: verifica direto
            return await finish_verification(interaction, nome, None, lang)
        await interaction.followup.send(
            embed=make_embed(t(lang, "clan_title", nome=nome), t(lang, "clan_body", nome=nome), color=GOLD),
            view=VerifyClanView(nome, clans, lang), ephemeral=True)


class VerifyButton(ui.Button):
    """Um botão de verificação por idioma: escolher o botão = escolher o idioma."""

    ROTULOS = {"pt": "VERIFICAR-SE", "en": "VERIFY", "es": "VERIFICARSE"}

    def __init__(self, lang: str):
        super().__init__(
            label=self.ROTULOS[lang], emoji=FLAG[lang], style=discord.ButtonStyle.success,
            custom_id=f"wc:verify:{lang}")
        self.lang = lang

    async def callback(self, interaction: discord.Interaction):
        bot, guild, member = interaction.client, interaction.guild, interaction.user
        lang = self.lang
        membro = get_role(bot, guild, "membro")
        if membro is None:
            return await reply(interaction, embed=error_embed(t(lang, "err_member_role"), lang))
        if membro in member.roles:
            return await reply(interaction, embed=make_embed(
                t(lang, "already_title"), t(lang, "already_body"), color=GREEN))
        await interaction.response.send_modal(VerifyModal(lang))


class VerifyView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        for lang in LANGS:
            self.add_item(VerifyButton(lang))


# ══════════════════════════════════════════════════════════════════════════════
# CARGO E APELIDO DO CLAN
# ══════════════════════════════════════════════════════════════════════════════
class ClanRoleSelect(ui.Select):
    def __init__(self, clans: list[tuple[str, dict]], page: int):
        start = page * 25
        options = [
            discord.SelectOption(
                label=f"[{sigla}] {info['nome']}"[:100],
                value=sigla,
                description="Clan aprovado",
                emoji="🏰",
            )
            for sigla, info in clans[start:start + 25]
        ]
        super().__init__(
            placeholder="Escolha seu clan",
            min_values=1,
            max_values=1,
            options=options,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        bot, guild, member = interaction.client, interaction.guild, interaction.user
        membro_role = get_role(bot, guild, "membro")
        if membro_role is None or membro_role not in member.roles:
            return await reply(interaction, embed=error_embed("Verifique-se primeiro no canal de verificação."))

        sigla = self.values[0]
        clans = await list_clans(bot, guild)
        info = clans.get(sigla)
        if not info or info.get("tipo") != "clan":
            return await reply(interaction, embed=error_embed("Esse clan não está mais disponível. Abra a lista novamente."))

        await interaction.response.defer()
        try:
            role = await ensure_clan_role(bot, guild, sigla)
            if role not in member.roles:
                await member.add_roles(role, reason=f"Escolha do clan {sigla}")
        except discord.HTTPException as exc:
            log.warning("Não consegui dar o cargo do clan %s para %s: %s", sigla, member, exc)
            return await reply(interaction, embed=error_embed("Não consegui atribuir o cargo do clan. Avise a administração."))

        roles_salvos = bot.store.guild(guild.id).get("clan_roles", {})
        antigos = [
            antigo
            for outra_sigla, role_id in roles_salvos.items()
            if outra_sigla != sigla
            and (antigo := guild.get_role(int(role_id))) is not None
            and antigo in member.roles
        ]
        cargos_antigos_removidos = True
        if antigos:
            try:
                await member.remove_roles(*antigos, reason=f"Troca para o clan {sigla}")
            except discord.HTTPException as exc:
                cargos_antigos_removidos = False
                log.warning("Não consegui remover cargos de clan antigos de %s: %s", member, exc)

        nick_ok, nick = await set_nick(member, sigla=sigla)
        partes = [f"cargo **{role.name}** atribuído"]
        if cargos_antigos_removidos and antigos:
            partes.append("cargo anterior removido")
        elif antigos:
            partes.append("não consegui remover o cargo anterior")
        partes.append(f"apelido atualizado para **{nick}**" if nick_ok else f"não consegui mudar o apelido (use **{nick}**)")

        await interaction.edit_original_response(
            content=f"✅ Clan **[{sigla}] {info['nome']}** selecionado: " + "; ".join(partes) + ".",
            embed=None,
            view=None,
        )
        await log_action(
            bot,
            guild,
            "🏰 Clan selecionado",
            f"{member.mention} escolheu **[{sigla}] {info['nome']}**; {', '.join(partes)}.",
            color=GREEN,
        )


class ClanRolePageButton(ui.Button):
    def __init__(self, label: str, delta: int):
        super().__init__(label=label, style=discord.ButtonStyle.secondary, row=1)
        self.delta = delta

    async def callback(self, interaction: discord.Interaction):
        view: ClanRoleSelectView = self.view
        pages = (len(view.clans) + 24) // 25
        page = (view.page + self.delta) % pages
        updated = ClanRoleSelectView(view.clans, page)
        await interaction.response.edit_message(embed=updated.embed(), view=updated)


class ClanRoleSelectView(ui.View):
    def __init__(self, clans: list[tuple[str, dict]], page: int = 0):
        super().__init__(timeout=300)
        self.clans = clans
        self.page = page
        self.add_item(ClanRoleSelect(clans, page))
        if len(clans) > 25:
            self.add_item(ClanRolePageButton("Página anterior", -1))
            self.add_item(ClanRolePageButton("Próxima página", 1))

    def embed(self) -> discord.Embed:
        pages = (len(self.clans) + 24) // 25
        return make_embed(
            "🏰 ESCOLHA SEU CLAN",
            "Selecione um clan aprovado. O bot dará o cargo correspondente e atualizará seu apelido.\n"
            f"Página **{self.page + 1}/{pages}**.",
            color=GOLD,
        )


class ClanRoleView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @ui.button(
        label="Escolher meu clan",
        emoji="🏰",
        style=discord.ButtonStyle.primary,
        custom_id="wc:clan:choose-role",
    )
    async def choose(self, interaction: discord.Interaction, button: ui.Button):
        bot, guild, member = interaction.client, interaction.guild, interaction.user
        membro_role = get_role(bot, guild, "membro")
        if membro_role is None or membro_role not in member.roles:
            return await reply(interaction, embed=error_embed("Verifique-se primeiro no canal de verificação."))
        clans = await list_clans(bot, guild)
        removidos = bot.store.guild(guild.id).get("removed_clans", [])
        opcoes = sorted(
            (
                (sigla, info)
                for sigla, info in clans.items()
                if info.get("tipo") == "clan" and sigla not in removidos
            ),
            key=lambda item: item[0],
        )
        if not opcoes:
            return await reply(interaction, embed=error_embed("Ainda não há clans aprovados para escolher."))
        view = ClanRoleSelectView(opcoes)
        await interaction.response.send_message(
            embed=view.embed(),
            view=view,
            ephemeral=True,
        )


# ══════════════════════════════════════════════════════════════════════════════
# CARGOS (gênero, orientação, notificações)
# ══════════════════════════════════════════════════════════════════════════════
async def set_language(interaction: discord.Interaction, key: str) -> None:
    """Idioma é exclusivo: escolher um troca o anterior (e clicar no mesmo não remove)."""
    bot, guild, member = interaction.client, interaction.guild, interaction.user
    lang = next(l for l, k in LANG_ROLE_KEY.items() if k == key)
    membro = get_role(bot, guild, "membro")
    if membro is not None and membro not in member.roles:
        return await reply(interaction, embed=error_embed(t(lang, "lang_need_member"), lang))
    role = get_role(bot, guild, key)
    if role is None:
        return await reply(interaction, embed=error_embed(f"Role **{ROLE_NAMES.get(key, key)}** not found.", lang))
    await interaction.response.defer(ephemeral=True)
    try:
        outros = [r for r in (get_role(bot, guild, k) for k in LANG_KEYS if k != key) if r and r in member.roles]
        if role not in member.roles:
            await member.add_roles(role, reason="Seleção de idioma")
        if outros:
            await member.remove_roles(*outros, reason="Seleção de idioma")
    except discord.Forbidden:
        return await reply(interaction, embed=error_embed(
            "Não tenho permissão para mexer nesse cargo. / I can't manage that role.", lang))
    await reply(interaction, embed=make_embed(
        t(lang, "lang_title"), t(lang, "lang_set", nome=LANG_NAMES[lang]), color=GREEN))


async def toggle_role(interaction: discord.Interaction, key: str) -> None:
    if key in LANG_KEYS:
        return await set_language(interaction, key)
    bot, guild, member = interaction.client, interaction.guild, interaction.user
    membro = get_role(bot, guild, "membro")
    if membro is not None and membro not in member.roles:
        return await reply(interaction, embed=error_embed("Verifique-se primeiro no canal de verificação."))
    role = get_role(bot, guild, key)
    if role is None:
        return await reply(interaction, embed=error_embed(f"O cargo **{ROLE_NAMES.get(key, key)}** não foi encontrado."))
    await interaction.response.defer(ephemeral=True)
    try:
        if role in member.roles:
            await member.remove_roles(role, reason="Seleção de cargos")
            texto, cor = f"Cargo **{role.name}** removido.", BROWN
        else:
            if key in GENDER_KEYS:  # gênero é exclusivo
                outros = [r for r in (get_role(bot, guild, k) for k in GENDER_KEYS if k != key) if r and r in member.roles]
                if outros:
                    await member.remove_roles(*outros, reason="Seleção de cargos")
            await member.add_roles(role, reason="Seleção de cargos")
            texto, cor = f"Cargo **{role.name}** adicionado!", GREEN
    except discord.Forbidden:
        return await reply(interaction, embed=error_embed(
            "Não tenho permissão para mexer nesse cargo. Avise a administração (o cargo do bot precisa estar no topo)."))
    await reply(interaction, embed=make_embed("🎭 Cargos", texto, color=cor))


class RoleButton(ui.Button):
    def __init__(self, key: str, label: str, emoji: str, group: str):
        style = (
            discord.ButtonStyle.danger if group == "adult"
            else discord.ButtonStyle.success if group == "notif"
            else discord.ButtonStyle.primary if group == "lang"
            else discord.ButtonStyle.secondary
        )
        super().__init__(label=label, emoji=emoji, style=style, custom_id=f"wc:role:{key}", row=GROUP_ROW[group])
        self.key = key

    async def callback(self, interaction: discord.Interaction):
        await toggle_role(interaction, self.key)


class RolesView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        for key, label, emoji, group in ROLE_BUTTONS:
            self.add_item(RoleButton(key, label, emoji, group))


# ══════════════════════════════════════════════════════════════════════════════
# CORES (apenas UM cargo de cor por vez)
# ══════════════════════════════════════════════════════════════════════════════
def _color_roles(bot, guild: discord.Guild) -> dict[str, discord.Role]:
    out = {}
    for key in COLOR_KEYS:
        role = get_role(bot, guild, key)
        if role is not None:
            out[key] = role
    return out


async def apply_color(interaction: discord.Interaction, slug: str) -> None:
    bot, guild, member = interaction.client, interaction.guild, interaction.user
    membro = get_role(bot, guild, "membro")
    if membro is not None and membro not in member.roles:
        return await reply(interaction, embed=error_embed("Verifique-se primeiro no canal de verificação."))
    roles = _color_roles(bot, guild)
    novo = roles.get(f"cor_{slug}")
    if novo is None:
        return await reply(interaction, embed=error_embed("Esse cargo de cor não foi encontrado. Avise a administração."))
    antigos = [r for r in member.roles if r in roles.values() and r != novo]
    try:
        if antigos:
            await member.remove_roles(*antigos, reason="Troca de cor")
        if novo not in member.roles:
            await member.add_roles(novo, reason="Escolha de cor")
    except discord.Forbidden:
        return await reply(interaction, embed=error_embed(
            "Não tenho permissão para entregar esse cargo. Avise a administração (o cargo do bot precisa estar no topo)."))
    nome = next(n for s, n, _, _ in COLORS if s == slug)
    await reply(interaction, embed=make_embed("🎨 Cor atualizada!", f"Agora o seu nome está na cor **{nome}**.", color=novo.colour.value or GOLD))


class ColorSelect(ui.Select):
    def __init__(self, part: int, items: list, placeholder: str):
        options = [discord.SelectOption(label=n, value=s, emoji=e) for s, n, _, e in items]
        super().__init__(custom_id=f"wc:color:{part}", placeholder=placeholder, options=options, min_values=1, max_values=1, row=part)

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.edit_message(view=ColorView())
        await apply_color(interaction, self.values[0])


class ColorView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(ColorSelect(0, COLORS[:15], "🎨 Escolha sua cor — Parte 1 (quentes e verdes)"))
        self.add_item(ColorSelect(1, COLORS[15:], "🎨 Escolha sua cor — Parte 2 (frias, rosas e neutras)"))

    @ui.button(label="Remover minha cor", emoji="🧼", style=discord.ButtonStyle.secondary, custom_id="wc:color:clear", row=2)
    async def clear(self, interaction: discord.Interaction, button: ui.Button):
        bot, guild, member = interaction.client, interaction.guild, interaction.user
        atuais = [r for r in member.roles if r in _color_roles(bot, guild).values()]
        if not atuais:
            return await reply(interaction, embed=make_embed("🎨 Cores", "Você não tem nenhuma cor no momento.", color=BROWN))
        try:
            await member.remove_roles(*atuais, reason="Remoção de cor")
        except discord.Forbidden:
            return await reply(interaction, embed=error_embed("Não tenho permissão para remover esse cargo."))
        await reply(interaction, embed=make_embed("🎨 Cor removida", "Seu nome voltou à cor padrão.", color=BROWN))


# ══════════════════════════════════════════════════════════════════════════════
# CLANS E PARCERIAS
# ══════════════════════════════════════════════════════════════════════════════
async def submit_review(interaction: discord.Interaction, kind: str, fields: list[tuple]) -> None:
    """Envia a solicitação para o canal de aprovações da administração."""
    bot, guild, user = interaction.client, interaction.guild, interaction.user
    channel = get_channel(bot, guild, "aprovacoes")
    if channel is None:
        return await reply(interaction, embed=error_embed("O canal de aprovações não foi encontrado. Avise a administração."))
    titulo = "📜 Novo registro de clan — PENDENTE" if kind == "clan" else "🤝 Nova solicitação de parceria — PENDENTE"
    embed = make_embed(
        titulo, f"Solicitante: {user.mention} (`{user}`)", color=BEIGE,
        footer=f"wc|{kind}|{user.id}", fields=fields,
    )
    try:
        await channel.send(embed=embed, view=ReviewView(), allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException:
        return await reply(interaction, embed=error_embed("Não consegui enviar sua solicitação. Tente novamente em instantes."))
    COOLDOWNS[(kind, user.id)] = time.time() + 120
    await reply(interaction, embed=make_embed(
        "📨 Solicitação enviada!",
        "A administração vai analisar o seu pedido. Você receberá uma mensagem privada com a resposta — "
        "deixe as mensagens privadas do servidor liberadas.", color=GREEN))
    await log_action(bot, guild, "📨 Solicitação recebida", f"{user.mention} enviou um pedido de **{'registro de clan' if kind == 'clan' else 'parceria'}**.")


def _validar_sigla(sigla: str) -> tuple[Optional[str], Optional[str]]:
    """Devolve (sigla normalizada, erro)."""
    sigla = sigla.strip()
    if not (1 <= len(sigla) <= 5 and sigla.isalpha()):
        return None, "A **sigla** precisa ter de 1 a 5 letras (sem números, espaços ou símbolos)."
    return sigla.upper(), None


# ---------- Registro de clan (2 etapas: o Discord limita modais a 5 campos) ----------
class ClanModal1(ui.Modal, title="Registrar clan • etapa 1/2"):
    nome = ui.TextInput(label="Nome do clan", max_length=32)
    sigla = ui.TextInput(label="Sigla (1 a 5 letras)", min_length=1, max_length=5)
    lider = ui.TextInput(label="Nick do líder", max_length=40)
    colider = ui.TextInput(label="Nick do co-líder", max_length=40, required=False)

    async def on_submit(self, interaction: discord.Interaction):
        sigla, erro = _validar_sigla(self.sigla.value)
        if erro:
            return await reply(interaction, embed=error_embed(erro + "\nClique em **REGISTRAR MEU CLAN** e tente de novo."))
        if sigla in await list_clans(interaction.client, interaction.guild):
            return await reply(interaction, embed=error_embed(f"A sigla **{sigla}** já está em uso por outro clan. Escolha outra e tente de novo."))
        dados = {
            "Nome do clan": self.nome.value.strip(),
            "Sigla": sigla,
            "Líder": self.lider.value.strip(),
            "Co-líder": self.colider.value.strip() or "—",
        }
        await interaction.response.send_message(
            embed=make_embed("📝 Etapa 1/2 concluída", "Falta pouco! Clique em **Continuar** para preencher a descrição e as vantagens do clan.", color=GOLD),
            view=ClanContinueView(dados, interaction.user.id), ephemeral=True,
        )


class ClanModal2(ui.Modal, title="Registrar clan • etapa 2/2"):
    descricao = ui.TextInput(label="Descrição do clan", style=discord.TextStyle.paragraph, max_length=500)
    vantagens = ui.TextInput(label="Vantagens do clan", style=discord.TextStyle.paragraph, max_length=500)

    def __init__(self, dados: dict):
        super().__init__()
        self.dados = dados

    async def on_submit(self, interaction: discord.Interaction):
        d = self.dados
        campos = [
            ("Nome do clan", d["Nome do clan"], True), ("Sigla", d["Sigla"], True),
            ("Líder", d["Líder"], True), ("Co-líder", d["Co-líder"], True),
            ("Descrição", self.descricao.value.strip(), False),
            ("Vantagens", self.vantagens.value.strip(), False),
        ]
        await submit_review(interaction, "clan", campos)


class ClanContinueView(ui.View):
    def __init__(self, dados: dict, owner_id: int):
        super().__init__(timeout=900)
        self.dados, self.owner_id = dados, owner_id

    @ui.button(label="Continuar (etapa 2/2)", emoji="➡️", style=discord.ButtonStyle.primary)
    async def cont(self, interaction: discord.Interaction, button: ui.Button):
        if interaction.user.id != self.owner_id:
            return await reply(interaction, embed=error_embed("Este formulário é de outra pessoa."))
        await interaction.response.send_modal(ClanModal2(self.dados))


class ClanRegisterView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @ui.button(label="REGISTRAR MEU CLAN", emoji="📝", style=discord.ButtonStyle.primary, custom_id="wc:clan:open")
    async def open(self, interaction: discord.Interaction, button: ui.Button):
        falta = cooldown_left("clan", interaction.user.id)
        if falta:
            return await reply(interaction, embed=error_embed(f"Você acabou de enviar um pedido. Aguarde {falta}s para enviar outro."))
        await interaction.response.send_modal(ClanModal1())


# ---------- Parceria ----------
class PartnerModal(ui.Modal, title="Começar parceria"):
    nome = ui.TextInput(label="Nome do clan", max_length=32)
    sigla = ui.TextInput(label="Sigla (1 a 5 letras)", min_length=1, max_length=5)
    lider = ui.TextInput(label="Nick do líder", max_length=40)
    descricao = ui.TextInput(label="Descrição / proposta de parceria", style=discord.TextStyle.paragraph, max_length=600)

    async def on_submit(self, interaction: discord.Interaction):
        sigla, erro = _validar_sigla(self.sigla.value)
        if erro:
            return await reply(interaction, embed=error_embed(erro + "\nClique em **COMEÇAR PARCERIA** e tente de novo."))
        if sigla in await list_clans(interaction.client, interaction.guild):
            return await reply(interaction, embed=error_embed(f"A sigla **{sigla}** já está em uso por outro clan. Escolha outra e tente de novo."))
        campos = [
            ("Nome do clan", self.nome.value.strip(), True), ("Sigla", sigla, True),
            ("Líder", self.lider.value.strip(), True),
            ("Descrição", self.descricao.value.strip(), False),
        ]
        await submit_review(interaction, "partner", campos)


class PartnerView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @ui.button(label="COMEÇAR PARCERIA", emoji="🤝", style=discord.ButtonStyle.success, custom_id="wc:partner:open")
    async def open(self, interaction: discord.Interaction, button: ui.Button):
        falta = cooldown_left("partner", interaction.user.id)
        if falta:
            return await reply(interaction, embed=error_embed(f"Você acabou de enviar um pedido. Aguarde {falta}s para enviar outro."))
        await interaction.response.send_modal(PartnerModal())


# ---------- Aprovação pela administração ----------
def read_review(message: discord.Message) -> Optional[tuple[str, int, dict]]:
    """Lê tipo, solicitante e campos direto do embed (assim nada se perde se o bot reiniciar)."""
    if not message.embeds or not message.embeds[0].footer or not message.embeds[0].footer.text:
        return None
    partes = message.embeds[0].footer.text.split("|")
    if len(partes) != 3 or partes[0] != "wc":
        return None
    campos = {f.name: f.value for f in message.embeds[0].fields}
    return partes[1], int(partes[2]), campos


def build_public(kind: str, f: dict, uid: int) -> tuple[discord.Embed, Optional[ui.View]]:
    sigla, nome = f.get("Sigla", "?"), f.get("Nome do clan", "?")
    if kind == "clan":
        embed = make_embed(f"⚜ [{sigla}] {nome}", f.get("Descrição"), color=GOLD, footer="WEST CENTRAL • Clan aprovado")
        embed.add_field(name="👑 Líder", value=f.get("Líder", "—"), inline=True)
        embed.add_field(name="🛡 Co-líder", value=f.get("Co-líder", "—"), inline=True)
        embed.add_field(name="📌 Representante", value=f"<@{uid}>", inline=True)
        embed.add_field(name="🌟 Vantagens", value=f.get("Vantagens", "—"), inline=False)
        return embed, ClanAnnouncementView()
    else:
        embed = make_embed(f"🤝 PARCERIA • [{sigla}] {nome}", f.get("Descrição"), color=BEIGE, footer="WEST CENTRAL • Parceiro oficial")
        embed.add_field(name="👑 Líder", value=f.get("Líder", "—"), inline=True)
        embed.add_field(name="📌 Representante", value=f"<@{uid}>", inline=True)
    return embed, None


def _edit_fields_from_announcement(
    message: discord.Message, sigla: str, registro: dict,
) -> dict[str, str]:
    embed = message.embeds[0]
    fields = {field.name: field.value for field in embed.fields}
    return {
        "Nome do clan": registro.get("nome") or sigla,
        "Sigla": sigla,
        "Líder": fields.get("👑 Líder", ""),
        "Co-líder": fields.get("🛡 Co-líder", "—"),
        "Descrição": embed.description or "",
        "Vantagens": fields.get("🌟 Vantagens", ""),
    }


class ClanAnnouncementView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @ui.button(
        label="Editar anúncio do clan",
        emoji="✏️",
        style=discord.ButtonStyle.secondary,
        custom_id="wc:clan:edit-announcement",
    )
    async def edit_announcement(self, interaction: discord.Interaction, button: ui.Button):
        if not interaction.message or not interaction.message.embeds:
            return await reply(interaction, embed=error_embed("Não consegui identificar este anúncio."))
        message = interaction.message
        clans = await list_clans(interaction.client, interaction.guild)
        removidos = interaction.client.store.guild(interaction.guild.id).get("removed_clans", [])
        title_match = re.match(r"^⚜ \[([A-Z0-9_-]{1,5})\]", message.embeds[0].title or "")
        found = next(
            (
                (sigla, info)
                for sigla, info in clans.items()
                if info.get("tipo") == "clan"
                and sigla not in removidos
                and (
                    str(info.get("announcement_message_id", "")) == str(message.id)
                    or (title_match and sigla == title_match.group(1))
                )
            ),
            None,
        )
        if found is None:
            return await reply(interaction, embed=error_embed("Este clan não está mais registrado."))
        sigla, registro = found
        if int(registro.get("owner_id", 0)) != interaction.user.id:
            return await reply(interaction, embed=error_embed("Só o líder que registrou este clan pode editar o anúncio."))
        if message.embeds[0].footer.text != "WEST CENTRAL • Clan aprovado":
            return await reply(interaction, embed=error_embed("Este anúncio não pode ser editado por este botão."))
        dados = _edit_fields_from_announcement(message, sigla, registro)
        await interaction.response.send_modal(
            ClanEditModal1(sigla, message.id, interaction.user.id, dados)
        )


class ClanEditModal1(ui.Modal):
    def __init__(self, sigla_atual: str, message_id: int, owner_id: int, dados: dict[str, str]):
        super().__init__(title="Editar clan • etapa 1/2")
        self.sigla_atual, self.message_id, self.owner_id = sigla_atual, message_id, owner_id
        self.dados = dados
        self.nome = ui.TextInput(
            label="Nome do clan", max_length=32, default=dados["Nome do clan"][:32],
        )
        self.sigla = ui.TextInput(
            label="Sigla (1 a 5 letras)", min_length=1, max_length=5, default=sigla_atual,
        )
        self.lider = ui.TextInput(
            label="Nick do líder", max_length=40, default=dados["Líder"][:40],
        )
        self.colider = ui.TextInput(
            label="Nick do co-líder", max_length=40, required=False, default=dados["Co-líder"][:40],
        )
        for item in (self.nome, self.sigla, self.lider, self.colider):
            self.add_item(item)

    async def on_submit(self, interaction: discord.Interaction):
        clans = await list_clans(interaction.client, interaction.guild)
        registro = clans.get(self.sigla_atual)
        removidos = interaction.client.store.guild(interaction.guild.id).get("removed_clans", [])
        if (
            interaction.user.id != self.owner_id
            or not registro
            or int(registro.get("owner_id", 0)) != self.owner_id
            or self.sigla_atual in removidos
        ):
            return await reply(interaction, embed=error_embed("Este pedido de edição não está mais válido."))
        nova_sigla, erro = _validar_sigla(self.sigla.value)
        if erro:
            return await reply(interaction, embed=error_embed(erro))
        if nova_sigla != self.sigla_atual and nova_sigla in clans:
            return await reply(interaction, embed=error_embed(f"A sigla **{nova_sigla}** já está em uso."))
        dados = dict(self.dados)
        dados.update({
            "Nome do clan": self.nome.value.strip(),
            "Sigla": nova_sigla,
            "Líder": self.lider.value.strip(),
            "Co-líder": self.colider.value.strip() or "—",
        })
        await interaction.response.send_message(
            embed=make_embed(
                "📝 Dados atualizados",
                "Clique em **Continuar** para editar a descrição e as vantagens.",
                color=GOLD,
            ),
            view=ClanEditContinueView(self.sigla_atual, self.message_id, self.owner_id, dados),
            ephemeral=True,
        )


class ClanEditContinueView(ui.View):
    def __init__(self, sigla_atual: str, message_id: int, owner_id: int, dados: dict[str, str]):
        super().__init__(timeout=900)
        self.sigla_atual, self.message_id, self.owner_id, self.dados = sigla_atual, message_id, owner_id, dados

    @ui.button(label="Continuar edição", emoji="➡️", style=discord.ButtonStyle.primary)
    async def continue_edit(self, interaction: discord.Interaction, button: ui.Button):
        if interaction.user.id != self.owner_id:
            return await reply(interaction, embed=error_embed("Este formulário é de outra pessoa."))
        await interaction.response.send_modal(
            ClanEditModal2(self.sigla_atual, self.message_id, self.owner_id, self.dados)
        )


class ClanEditModal2(ui.Modal):
    def __init__(self, sigla_atual: str, message_id: int, owner_id: int, dados: dict[str, str]):
        super().__init__(title="Editar clan • etapa 2/2")
        self.sigla_atual, self.message_id, self.owner_id, self.dados = (
            sigla_atual, message_id, owner_id, dados,
        )
        self.descricao = ui.TextInput(
            label="Descrição do clan",
            style=discord.TextStyle.paragraph,
            max_length=500,
            default=dados["Descrição"][:500],
        )
        self.vantagens = ui.TextInput(
            label="Vantagens do clan",
            style=discord.TextStyle.paragraph,
            max_length=500,
            default=dados["Vantagens"][:500],
        )
        self.add_item(self.descricao)
        self.add_item(self.vantagens)

    async def on_submit(self, interaction: discord.Interaction):
        if interaction.user.id != self.owner_id:
            return await reply(interaction, embed=error_embed("Este formulário é de outra pessoa."))
        dados = dict(self.dados)
        dados["Descrição"] = self.descricao.value.strip()
        dados["Vantagens"] = self.vantagens.value.strip()
        await interaction.response.defer(ephemeral=True, thinking=True)
        ok, falhas = await atualizar_anuncio_clan(
            interaction.client,
            interaction.guild,
            self.sigla_atual,
            self.message_id,
            self.owner_id,
            dados,
        )
        if ok:
            await log_action(
                interaction.client,
                interaction.guild,
                "✏️ Anúncio de clan atualizado" if not falhas else "⚠️ Edição do clan parcial",
                f"{interaction.user.mention} atualizou **[{dados['Sigla']}] {dados['Nome do clan']}**."
                + (f" Falhas: {'; '.join(falhas)}" if falhas else ""),
                color=GREEN if not falhas else GOLD,
            )
            texto = (
                f"✅ Anúncio de **[{dados['Sigla']}] {dados['Nome do clan']}** atualizado."
                if not falhas else
                f"⚠️ Os dados foram salvos, mas algumas alterações falharam: {'; '.join(falhas)}"
            )
        else:
            texto = "❌ Não consegui atualizar o anúncio: " + "; ".join(falhas)
        await interaction.followup.send(texto, ephemeral=True)


async def atualizar_anuncio_clan(
    bot,
    guild: discord.Guild,
    old_sigla: str,
    announcement_message_id: int,
    owner_id: int,
    dados: dict[str, str],
) -> tuple[bool, list[str]]:
    clans = await list_clans(bot, guild)
    registro = clans.get(old_sigla)
    nova_sigla = dados["Sigla"]
    removidos = bot.store.guild(guild.id).get("removed_clans", [])
    if (
        not registro
        or registro.get("tipo") != "clan"
        or int(registro.get("owner_id", 0)) != owner_id
        or old_sigla in removidos
    ):
        return False, ["clan não encontrado ou você não é o líder registrado"]
    if nova_sigla != old_sigla and nova_sigla in clans:
        return False, [f"a sigla {nova_sigla} já está em uso"]

    anuncio_channel = get_channel(bot, guild, "clans-anuncios")
    if anuncio_channel is None:
        return False, ["canal clans-anuncios não encontrado"]
    try:
        anuncio = await anuncio_channel.fetch_message(announcement_message_id)
    except discord.NotFound:
        return False, ["mensagem do anúncio não encontrada"]
    except discord.HTTPException as exc:
        return False, [f"não consegui acessar o anúncio ({exc.status})"]

    lista_channel = get_channel(bot, guild, "lista-de-clans")
    lista_message = None
    falhas = []
    list_message_id = registro.get("list_message_id")
    if lista_channel and list_message_id:
        try:
            lista_message = await lista_channel.fetch_message(int(list_message_id))
        except discord.NotFound:
            lista_message = None
        except discord.HTTPException as exc:
            falhas.append(f"não consegui acessar a lista de clans ({exc.status})")
    if lista_channel and lista_message is None:
        prefixo = f"⚜ **[{old_sigla}] "
        try:
            async for candidate in lista_channel.history(limit=None):
                if (candidate.content or "").startswith(prefixo):
                    lista_message = candidate
                    list_message_id = candidate.id
                    break
        except discord.HTTPException as exc:
            falhas.append(f"não consegui consultar a lista de clans ({exc.status})")
    elif lista_channel is None and registro.get("list_message_id"):
        falhas.append("canal lista-de-clans não encontrado")

    roles_map = bot.store.guild(guild.id).get("clan_roles", {})
    mapped_role_id = roles_map.get(old_sigla)
    clan_role = guild.get_role(int(mapped_role_id)) if mapped_role_id else None
    if clan_role is None:
        clan_role = discord.utils.get(guild.roles, name=f"Clan • {old_sigla}")
    member_role = discord.utils.get(guild.roles, name=f"{old_sigla} Membro")
    old_roles = [role for role in (clan_role, member_role) if role is not None]
    old_role_ids = {role.id for role in old_roles}
    if nova_sigla != old_sigla:
        nomes_alvo = {f"Clan • {nova_sigla}", f"{nova_sigla} Membro"}
        conflitos = [
            role for role in guild.roles
            if role.name in nomes_alvo and role.id not in old_role_ids
        ]
        if conflitos:
            return False, [f"já existe um cargo com o nome `{conflitos[0].name}`"]

    if not update_clan_registration(
        bot,
        guild,
        old_sigla,
        nova_sigla,
        dados["Nome do clan"],
        owner_id=owner_id,
        announcement_message_id=announcement_message_id,
        list_message_id=int(list_message_id) if list_message_id else None,
    ):
        return False, ["não consegui atualizar o registro; tente novamente"]

    for role in old_roles:
        novo_nome = f"Clan • {nova_sigla}" if role.id == getattr(clan_role, "id", None) else f"{nova_sigla} Membro"
        if role.name != novo_nome:
            try:
                await role.edit(name=novo_nome, reason=f"Atualização da sigla do clan {old_sigla}")
            except discord.HTTPException as exc:
                falhas.append(f"não consegui renomear o cargo `{role.name}` ({exc.status})")

    embed, view = build_public("clan", dados, owner_id)
    try:
        await anuncio.edit(embed=embed, view=view)
    except discord.HTTPException as exc:
        falhas.append(f"não consegui atualizar a mensagem de anúncio ({exc.status})")
    if lista_channel and lista_message:
        conteudo = f"⚜ **[{nova_sigla}] {dados['Nome do clan']}** — Líder: {dados['Líder']}"
        try:
            await lista_message.edit(
                content=conteudo,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.HTTPException as exc:
            falhas.append(f"não consegui atualizar a mensagem na lista ({exc.status})")

    if nova_sigla != old_sigla:
        nick_failures = 0
        for member in guild.members:
            atual = member.nick or ""
            prefixo = atual.split("|", 1)[0].strip().upper() if "|" in atual else ""
            if prefixo != old_sigla and not any(role.id in old_role_ids for role in member.roles):
                continue
            ok, _ = await set_nick(member, sigla=nova_sigla)
            if not ok:
                nick_failures += 1
        if nick_failures:
            falhas.append(f"não consegui atualizar o apelido de {nick_failures} membro(s)")

    return True, falhas


async def instalar_botoes_edicao_clan(bot, guild: discord.Guild) -> None:
    state = bot.store.guild(guild.id)
    if state.get("clan_edit_buttons_v1"):
        return
    clans = {
        sigla: info for sigla, info in (await list_clans(bot, guild)).items()
        if info.get("tipo") == "clan"
        and sigla not in bot.store.guild(guild.id).get("removed_clans", [])
    }
    if not clans:
        state["clan_edit_buttons_v1"] = True
        bot.store.save()
        return
    anuncio_channel = get_channel(bot, guild, "clans-anuncios")
    lista_channel = get_channel(bot, guild, "lista-de-clans")
    if anuncio_channel is None:
        log.warning("Não consegui instalar botões de edição: canal clans-anuncios ausente em %s", guild.name)
        return

    encontrados = {}
    falhas = []
    try:
        async for message in anuncio_channel.history(limit=None):
            if not message.embeds:
                continue
            embed = message.embeds[0]
            if embed.footer.text != "WEST CENTRAL • Clan aprovado":
                continue
            match = re.match(r"^⚜ \[([A-Z0-9_-]{1,5})\]", embed.title or "")
            if not match or match.group(1) not in clans:
                continue
            sigla = match.group(1)
            encontrados[sigla] = message
            has_button = any(
                getattr(component, "custom_id", None) == "wc:clan:edit-announcement"
                for row in message.components
                for component in row.children
            )
            if not has_button:
                try:
                    await message.edit(view=ClanAnnouncementView())
                except discord.HTTPException as exc:
                    falhas.append(f"não consegui atualizar o anúncio [{sigla}] ({exc.status})")
    except discord.HTTPException as exc:
        log.warning("Não consegui ler os anúncios de clans em %s: %s", guild.name, exc)
        return

    listas = {}
    if lista_channel:
        try:
            async for message in lista_channel.history(limit=None):
                content = message.content or ""
                for sigla in clans:
                    if content.startswith(f"⚜ **[{sigla}] "):
                        listas[sigla] = message
        except discord.HTTPException as exc:
            falhas.append(f"não consegui consultar a lista de clans ({exc.status})")

    for sigla, registro in clans.items():
        anuncio = encontrados.get(sigla)
        if anuncio is None:
            falhas.append(f"não encontrei o anúncio [{sigla}]")
            continue
        update_clan_message_ids(
            guild,
            sigla,
            announcement_message_id=anuncio.id,
            list_message_id=listas[sigla].id if sigla in listas else None,
        )
    if falhas:
        log.warning("Botões de edição de clans pendentes em %s: %s", guild.name, "; ".join(falhas))
        return
    state["clan_edit_buttons_v1"] = True
    bot.store.save()


async def finalize_review(
    interaction: discord.Interaction, message: discord.Message, approved: bool, motivo: str = ""
) -> None:
    bot, guild = interaction.client, interaction.guild
    if message.id in PROCESSING:
        return
    PROCESSING.add(message.id)
    try:
        info = read_review(message)
        if info is None:
            return await reply(interaction, embed=error_embed("Não consegui ler esta solicitação."))
        kind, uid, f = info
        agora = f"<t:{int(time.time())}:f>"
        destino = None
        nick_info = ""
        if approved:
            if f.get("Sigla", "").upper() in await list_clans(bot, guild):
                return await reply(interaction, embed=error_embed(
                    f"A sigla **{f.get('Sigla')}** já está em uso por outro clan. Recuse este pedido e peça para trocar a sigla."))
            destino = get_channel(bot, guild, "clans-anuncios")
            if destino is None:
                return await reply(interaction, embed=error_embed("O canal **clans-anuncios** não foi encontrado."))
            embed, view = build_public(kind, f, uid)
            anuncio = await destino.send(embed=embed, view=view, allowed_mentions=discord.AllowedMentions.none())
            lista = get_channel(bot, guild, "lista-de-clans")
            mensagem_lista = None
            if lista:
                icone = "⚜" if kind == "clan" else "🤝"
                mensagem_lista = await lista.send(
                    f"{icone} **[{f['Sigla']}] {f['Nome do clan']}** — Líder: {f['Líder']}",
                    allowed_mentions=discord.AllowedMentions.none(),
                )
            register_clan(
                bot,
                guild,
                f["Sigla"],
                f["Nome do clan"],
                kind,
                uid,
                announcement_message_id=anuncio.id,
                list_message_id=mensagem_lista.id if mensagem_lista else None,
            )
            role_key = "clan_lider" if kind == "clan" else "parceiro"
            role = get_role(bot, guild, role_key)
            solicitante = guild.get_member(uid)
            if solicitante:
                if role:
                    try:
                        await solicitante.add_roles(role, reason="Aprovação de clan/parceria")
                    except discord.Forbidden:
                        log.warning("Sem permissão para dar o cargo %s", role_key)
                ok, nick = await set_nick(solicitante, f["Sigla"])
                nick_info = f"Apelido: **{nick}**" if ok else f"não consegui mudar o apelido de {solicitante.mention} (deveria ser **{nick}**)"

        novo = message.embeds[0].copy()
        status = "APROVADO ✅" if approved else "RECUSADO ❌"
        novo.title = (novo.title or "").replace("PENDENTE", status)
        novo.colour = GREEN if approved else RED
        novo.add_field(name="Decisão", value=f"{status} por {interaction.user.mention} em {agora}", inline=False)
        if not approved and motivo:
            novo.add_field(name="Motivo", value=motivo[:1000], inline=False)
        await message.edit(embed=novo, view=None)

        membro = guild.get_member(uid)
        if membro:
            if approved:
                txt = f"🎉 Seu pedido de **{'clan' if kind == 'clan' else 'parceria'}** (**{f['Nome do clan']}**) foi **aprovado** e já está em {destino.mention}!"
                if nick_info.startswith("Apelido"):
                    txt += f"\n🏷 Seu apelido no servidor agora é {nick_info.split(': ', 1)[1]}."
            else:
                txt = f"Seu pedido de **{'clan' if kind == 'clan' else 'parceria'}** (**{f['Nome do clan']}**) foi **recusado**."
                if motivo:
                    txt += f"\n**Motivo:** {motivo}"
            try:
                await membro.send(embed=make_embed("WEST CENTRAL", txt, color=GREEN if approved else RED))
            except discord.HTTPException:
                pass

        await log_action(
            bot, guild, f"{'✅' if approved else '❌'} Solicitação {status.split()[0].lower()}",
            f"{interaction.user.mention} {'aprovou' if approved else 'recusou'} o pedido de <@{uid}> — **{f.get('Nome do clan', '?')}** ({'clan' if kind == 'clan' else 'parceria'}).",
            color=GREEN if approved else RED,
        )
        try:
            await interaction.followup.send(("Pronto! ✅ " + nick_info) if approved else "Solicitação recusada.", ephemeral=True)
        except discord.HTTPException:
            pass
    finally:
        PROCESSING.discard(message.id)


class RejectModal(ui.Modal, title="Recusar solicitação"):
    motivo = ui.TextInput(label="Motivo (opcional)", style=discord.TextStyle.paragraph, required=False, max_length=300)

    def __init__(self, message: discord.Message):
        super().__init__()
        self.message = message

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        await finalize_review(interaction, self.message, False, self.motivo.value.strip())


class ReviewView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @ui.button(label="Aprovar", emoji="✅", style=discord.ButtonStyle.success, custom_id="wc:rev:approve")
    async def approve(self, interaction: discord.Interaction, button: ui.Button):
        if not is_approver(interaction.client, interaction.user):
            return await reply(interaction, embed=error_embed("Apenas Moderador, Administrador ou Pires podem aprovar."))
        await interaction.response.defer(ephemeral=True)
        await finalize_review(interaction, interaction.message, True)

    @ui.button(label="Recusar", emoji="❌", style=discord.ButtonStyle.danger, custom_id="wc:rev:reject")
    async def reject(self, interaction: discord.Interaction, button: ui.Button):
        if not is_approver(interaction.client, interaction.user):
            return await reply(interaction, embed=error_embed("Apenas Moderador, Administrador ou Pires podem recusar."))
        await interaction.response.send_modal(RejectModal(interaction.message))
