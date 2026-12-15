"""Painel administrativo interativo para substituir os comandos de barra."""
from __future__ import annotations

import asyncio
import logging

import discord
from discord import app_commands, ui

import convites
import xingamentos
from data import (
    CATEGORIES, COLOR_KEYS, GOLD, GREEN, GENDER_KEYS, ROLE_NAMES,
)
from helpers import get_channel, get_role, is_approver, log_action, make_embed, remove_clan
from setup_guild import run_setup

log = logging.getLogger("west")


def _main_embed() -> discord.Embed:
    return make_embed(
        "🧭 PAINEL DA WEST CENTRAL",
        "Use os botões para acessar as ferramentas administrativas.\n\n"
        "**Moderação:** consultar e remover avisos; resetar verificações.\n"
        "**Servidor:** executar setup e conferir o status.\n"
        "**Clans:** remover um clan da lista.\n"
        "**Publicações:** anúncios, notícias e mensagens do bot.\n"
        "**Convites:** ver o top 5 de quem mais trouxe pessoas.\n\n"
        "O comando `/convite` continua disponível separadamente.",
        color=GOLD,
        footer="WEST CENTRAL • Painel privado",
    )


def _status_text(bot, guild: discord.Guild) -> str:
    roles_missing = [
        name for key, name in ROLE_NAMES.items() if get_role(bot, guild, key) is None
    ]
    channels_missing = [
        base
        for category in CATEGORIES
        for base, *_ in category["channels"]
        if get_channel(bot, guild, base) is None
    ]
    total_channels = sum(len(category["channels"]) for category in CATEGORIES)
    lines = [
        f"🎭 Cargos: **{len(ROLE_NAMES) - len(roles_missing)}/{len(ROLE_NAMES)}**",
        f"💬 Canais: **{total_channels - len(channels_missing)}/{total_channels}**",
    ]
    if roles_missing:
        lines.append("Faltam cargos: " + ", ".join(roles_missing[:15]))
    if channels_missing:
        lines.append("Faltam canais: " + ", ".join(channels_missing))
    if not roles_missing and not channels_missing:
        lines.append("✅ Tudo configurado.")
    return "\n".join(lines)


def _warning_records(bot, guild: discord.Guild) -> list[tuple[int, int]]:
    data = bot.store.guild(guild.id).get("xingamentos", {})
    return sorted(
        (
            (int(user_id), max(0, int(count)))
            for user_id, count in data.items()
            if int(count) > 0
        ),
        key=lambda item: (-item[1], item[0]),
    )


def _is_admin(interaction: discord.Interaction) -> bool:
    return interaction.user.guild_permissions.administrator


class PanelView(ui.View):
    def __init__(self):
        super().__init__(timeout=900)

    @ui.button(label="Xingamentos", emoji="⚠️", style=discord.ButtonStyle.danger, row=0)
    async def warnings(self, interaction: discord.Interaction, button: ui.Button):
        view = WarningsView(interaction.client, interaction.guild)
        await interaction.response.edit_message(embed=view.embed(), view=view)

    @ui.button(label="Moderação", emoji="🛡️", row=0)
    async def moderation(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(
            embed=make_embed("🛡️ MODERAÇÃO", "Gerencie verificações e avisos.", color=GOLD),
            view=ModerationView(),
        )

    @ui.button(label="Servidor", emoji="⚙️", row=0)
    async def server(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(
            embed=make_embed("⚙️ SERVIDOR", "Configure os canais, cargos e painéis ou confira o status.", color=GOLD),
            view=ServerView(),
        )

    @ui.button(label="Clans", emoji="🏰", row=0)
    async def clans(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(
            embed=make_embed("🏰 CLANS", "Remova um clan desfeito da lista de opções da verificação.", color=GOLD),
            view=ClanView(),
        )

    @ui.button(label="Publicações", emoji="📣", row=1)
    async def publications(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(
            embed=make_embed("📣 PUBLICAÇÕES", "Publique anúncios, notícias ou uma mensagem do bot.", color=GOLD),
            view=PublicationsView(),
        )

    @ui.button(label="Top convites", emoji="📈", row=1)
    async def invite_top(self, interaction: discord.Interaction, button: ui.Button):
        ranking = convites.top_convidadores(interaction.client, interaction.guild.id)
        if ranking:
            medals = ("🥇", "🥈", "🥉", "4️⃣", "5️⃣")
            lines = [
                f"{medals[index]} <@{user_id}> — **{total}** pessoa(s)"
                for index, (user_id, total) in enumerate(ranking)
            ]
            description = "\n".join(lines)
        else:
            description = "Ainda não há convites identificados para mostrar."
        description += "\n\nConta os usos disponíveis dos convites ativos e novas entradas identificadas pelo bot."
        await interaction.response.edit_message(
            embed=make_embed("🏆 TOP 5 CONVIDADORES", description, color=GOLD),
            view=InviteRankingView(),
        )


class BackButton(ui.Button):
    def __init__(self):
        super().__init__(label="Voltar ao painel", emoji="↩️", style=discord.ButtonStyle.secondary, row=4)

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.edit_message(embed=_main_embed(), view=PanelView())


class InviteRankingView(ui.View):
    def __init__(self):
        super().__init__(timeout=900)
        self.add_item(BackButton())


class WarningsSelect(ui.Select):
    def __init__(self, view: WarningsView):
        start = view.page * 25
        records = view.records[start:start + 25]
        options = []
        for user_id, count in records:
            member = view.guild.get_member(user_id)
            label = member.display_name if member else f"Usuário {user_id}"
            options.append(discord.SelectOption(
                label=f"{label} • {count} aviso(s)"[:100],
                value=str(user_id),
                description=f"ID {user_id}",
                default=view.selected_user == user_id,
            ))
        super().__init__(
            placeholder="Selecione um membro com avisos",
            min_values=1,
            max_values=1,
            options=options,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        self.view.selected_user = int(self.values[0])
        await interaction.response.edit_message(embed=self.view.embed(), view=self.view)


class WarningActionButton(ui.Button):
    def __init__(self, label: str, amount: int, *, clear_mute: bool = False):
        super().__init__(
            label=label,
            style=discord.ButtonStyle.danger if amount == 0 or clear_mute else discord.ButtonStyle.secondary,
            row=1,
        )
        self.amount = amount
        self.clear_mute = clear_mute

    async def callback(self, interaction: discord.Interaction):
        view: WarningsView = self.view
        if not is_approver(interaction.client, interaction.user):
            return await interaction.response.send_message(
                "Apenas moderadores, administradores ou aprovadores podem alterar avisos.",
                ephemeral=True,
            )
        if view.selected_user is None:
            return await interaction.response.send_message(
                "Selecione um membro na lista primeiro.",
                ephemeral=True,
            )

        await interaction.response.defer()
        removidos, mute_removido = await xingamentos.remover_aviso(
            interaction.client,
            interaction.guild,
            view.selected_user,
            quantidade=self.amount,
            remover_mute=self.clear_mute,
        )
        if not removidos and not mute_removido:
            detalhe = (
                "Esse membro não tem avisos registrados nem mute ativo."
                if self.clear_mute
                else "Esse membro não tem avisos registrados."
            )
            return await interaction.edit_original_response(
                content=detalhe,
                embed=view.embed(),
                view=view,
            )

        partes = []
        if removidos:
            partes.append(f"{removidos} aviso(s) removido(s)")
        if mute_removido:
            partes.append("mute removido")
        membro = interaction.guild.get_member(view.selected_user)
        mention = membro.mention if membro else f"<@{view.selected_user}>"
        updated = WarningsView(interaction.client, interaction.guild)
        await interaction.edit_original_response(
            content=f"✅ {mention}: {', '.join(partes)}.",
            embed=updated.embed(),
            view=updated,
        )
        await log_action(
            interaction.client,
            interaction.guild,
            "🧹 Aviso de xingamento removido",
            f"{interaction.user.mention} aplicou ({', '.join(partes)}) para {mention}.",
            color=GREEN,
        )


class WarningPageButton(ui.Button):
    def __init__(self, label: str, delta: int):
        super().__init__(label=label, style=discord.ButtonStyle.secondary, row=2)
        self.delta = delta

    async def callback(self, interaction: discord.Interaction):
        view: WarningsView = self.view
        pages = max(1, (len(view.records) + 24) // 25)
        view.page = (view.page + self.delta) % pages
        view.selected_user = None
        updated = WarningsView(interaction.client, interaction.guild, page=view.page)
        await interaction.response.edit_message(embed=updated.embed(), view=updated)


class WarningsView(ui.View):
    def __init__(self, bot, guild: discord.Guild, *, page: int = 0, selected_user: int | None = None):
        super().__init__(timeout=900)
        self.bot = bot
        self.guild = guild
        self.records = _warning_records(bot, guild)
        self.page = page
        self.selected_user = selected_user
        if self.records:
            self.add_item(WarningsSelect(self))
            self.add_item(WarningActionButton("Remover 1", 1))
            self.add_item(WarningActionButton("Remover 2", 2))
            self.add_item(WarningActionButton("Zerar avisos", 0))
            self.add_item(WarningActionButton("Zerar + desmutar", 0, clear_mute=True))
            pages = (len(self.records) + 24) // 25
            if pages > 1:
                self.add_item(WarningPageButton("Página anterior", -1))
                self.add_item(WarningPageButton("Próxima página", 1))
        self.add_item(BackButton())

    def embed(self) -> discord.Embed:
        if not self.records:
            description = "Nenhum membro tem avisos de xingamento registrados."
        else:
            start = self.page * 25
            current = self.records[start:start + 25]
            linhas = []
            for user_id, count in current:
                member = self.guild.get_member(user_id)
                nome = member.display_name if member else f"Usuário {user_id}"
                linhas.append(f"• **{nome}** (<@{user_id}>): **{count}/{xingamentos.LIMITE - 1}**")
            description = "\n".join(linhas)
            pages = (len(self.records) + 24) // 25
            description += f"\n\nPágina **{self.page + 1}/{pages}** • selecione alguém e escolha a ação."
            if self.selected_user is not None:
                count = dict(self.records).get(self.selected_user, 0)
                description += f"\nSelecionado: <@{self.selected_user}> • **{count}** aviso(s)."
        return make_embed("⚠️ AVISOS DE XINGAMENTO", description, color=GOLD)


class ServerView(ui.View):
    def __init__(self):
        super().__init__(timeout=900)

    @ui.button(label="Executar setup", emoji="🔧", row=0)
    async def setup(self, interaction: discord.Interaction, button: ui.Button):
        await _run_setup(interaction, refresh=False)

    @ui.button(label="Atualizar painéis", emoji="🔄", row=0)
    async def refresh(self, interaction: discord.Interaction, button: ui.Button):
        await _run_setup(interaction, refresh=True)

    @ui.button(label="Ver status", emoji="📊", row=0)
    async def status(self, interaction: discord.Interaction, button: ui.Button):
        text = _status_text(interaction.client, interaction.guild)
        await interaction.response.edit_message(
            embed=make_embed("📊 STATUS DO SERVIDOR", text, color=GOLD),
            view=StatusView(),
        )

    async def on_timeout(self):
        self.stop()

    @ui.button(label="Voltar ao painel", emoji="↩️", row=4)
    async def back(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(embed=_main_embed(), view=PanelView())


class StatusView(ui.View):
    def __init__(self):
        super().__init__(timeout=900)
        self.add_item(BackButton())


async def _run_setup(interaction: discord.Interaction, *, refresh: bool):
    if not _is_admin(interaction):
        return await interaction.response.send_message("Apenas administradores.", ephemeral=True)
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        report = await run_setup(interaction.client, interaction.guild, refresh=refresh)
    except discord.Forbidden:
        return await interaction.followup.send(
            "❌ Sem permissão. Dê **Administrador** ao bot e suba o cargo dele para o topo.",
            ephemeral=True,
        )
    await interaction.followup.send(
        "✅ Configuração verificada.\n" + ("\n".join(report) or "Tudo já estava no lugar."),
        ephemeral=True,
    )


class ModerationView(ui.View):
    def __init__(self):
        super().__init__(timeout=900)

    @ui.button(label="Resetar verificações", emoji="🔄", style=discord.ButtonStyle.danger, row=0)
    async def reset(self, interaction: discord.Interaction, button: ui.Button):
        if not _is_admin(interaction):
            return await interaction.response.send_message("Apenas administradores.", ephemeral=True)
        await interaction.response.edit_message(
            embed=make_embed(
                "🔄 RESET DE VERIFICAÇÃO",
                "Escolha o tipo de reset. A próxima tela pedirá confirmação antes de executar.",
                color=GOLD,
            ),
            view=ResetOptionsView(),
        )

    @ui.button(label="Voltar ao painel", emoji="↩️", row=4)
    async def back(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(embed=_main_embed(), view=PanelView())


class ResetOptionsView(ui.View):
    def __init__(self):
        super().__init__(timeout=900)

    async def choose(self, interaction: discord.Interaction, *, extras: bool, staff: bool):
        await interaction.response.edit_message(
            embed=make_embed(
                "⚠️ CONFIRMAR RESET",
                f"Remover cargo Membro{' e cargos extras' if extras else ''}?"
                f"{' Inclui a staff.' if staff else ' Staff será preservada.'}\n"
                "Os apelidos personalizados também serão removidos.",
                color=GOLD,
            ),
            view=ResetConfirmView(extras=extras, staff=staff),
        )

    @ui.button(label="Completo", row=0)
    async def full(self, interaction: discord.Interaction, button: ui.Button):
        await self.choose(interaction, extras=True, staff=False)

    @ui.button(label="Só Membro", row=0)
    async def basic(self, interaction: discord.Interaction, button: ui.Button):
        await self.choose(interaction, extras=False, staff=False)

    @ui.button(label="Completo + staff", row=1)
    async def full_staff(self, interaction: discord.Interaction, button: ui.Button):
        await self.choose(interaction, extras=True, staff=True)

    @ui.button(label="Só Membro + staff", row=1)
    async def basic_staff(self, interaction: discord.Interaction, button: ui.Button):
        await self.choose(interaction, extras=False, staff=True)

    @ui.button(label="Cancelar", style=discord.ButtonStyle.secondary, row=4)
    async def cancel(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(embed=_main_embed(), view=PanelView())


class ResetConfirmView(ui.View):
    def __init__(self, *, extras: bool, staff: bool):
        super().__init__(timeout=900)
        self.extras = extras
        self.staff = staff

    @ui.button(label="CONFIRMAR RESET", style=discord.ButtonStyle.danger, row=0)
    async def confirm(self, interaction: discord.Interaction, button: ui.Button):
        if not _is_admin(interaction):
            return await interaction.response.send_message("Apenas administradores.", ephemeral=True)
        await _reset_verifications(interaction, extras=self.extras, staff=self.staff)

    @ui.button(label="Cancelar", style=discord.ButtonStyle.secondary, row=0)
    async def cancel(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(
            embed=make_embed("🛡️ MODERAÇÃO", "O reset foi cancelado.", color=GOLD),
            view=ModerationView(),
        )


async def _reset_verifications(interaction: discord.Interaction, *, extras: bool, staff: bool):
    bot, guild = interaction.client, interaction.guild
    if get_role(bot, guild, "membro") is None:
        return await interaction.response.send_message("❌ Cargo **Membro** não encontrado.", ephemeral=True)
    await interaction.response.defer(ephemeral=True, thinking=True)

    keys = {"membro", "adulto"}
    if extras:
        keys.update(GENDER_KEYS)
        keys.update(COLOR_KEYS)
        keys.update({
            "heterossexual", "homossexual", "bissexual", "pansexual", "assexual",
            "notif_westbound", "notif_servidor", "notif_avisos",
        })
    roles = {role for role in (get_role(bot, guild, key) for key in keys) if role is not None}
    me = guild.me
    done = skipped = failed = 0

    for member in guild.members:
        if member.bot or member.id == guild.owner_id:
            skipped += 1
            continue
        if not staff and is_approver(bot, member):
            skipped += 1
            continue
        if me and member.top_role >= me.top_role:
            failed += 1
            continue
        current_roles = [role for role in member.roles if role in roles]
        reset_nick = member.nick is not None
        if not current_roles and not reset_nick:
            skipped += 1
            continue
        try:
            if current_roles:
                await member.remove_roles(*current_roles, reason="Reset de verificação em massa — WEST CENTRAL")
            if reset_nick:
                await member.edit(nick=None, reason="Reset de verificação em massa — WEST CENTRAL")
            done += 1
            await asyncio.sleep(0.35)
        except discord.HTTPException:
            failed += 1

    await log_action(
        bot,
        guild,
        "🔄 Reset de verificação executado",
        f"{interaction.user.mention} resetou a verificação de **{done}** membro(s) "
        f"(pulados: {skipped} • falhas: {failed}).",
        color=GOLD,
    )
    await interaction.followup.send(
        f"✅ Reset concluído!\n• **Desverificados:** {done}\n• **Pulados:** {skipped}\n• **Falhas:** {failed}",
        ephemeral=True,
    )


class ClanView(ui.View):
    def __init__(self):
        super().__init__(timeout=900)

    @ui.button(label="Remover clan", emoji="🗑️", style=discord.ButtonStyle.danger, row=0)
    async def remove(self, interaction: discord.Interaction, button: ui.Button):
        if not _is_admin(interaction):
            return await interaction.response.send_message("Apenas administradores.", ephemeral=True)
        await interaction.response.send_modal(RemoveClanModal())

    @ui.button(label="Voltar ao painel", emoji="↩️", row=4)
    async def back(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(embed=_main_embed(), view=PanelView())


class RemoveClanModal(ui.Modal, title="Remover clan"):
    sigla = ui.TextInput(label="Sigla do clan", placeholder="Ex.: TSV", min_length=1, max_length=5)

    async def on_submit(self, interaction: discord.Interaction):
        if not _is_admin(interaction):
            return await interaction.response.send_message("Apenas administradores.", ephemeral=True)
        await interaction.response.defer(ephemeral=True, thinking=True)
        sigla = self.sigla.value.strip().upper()
        ok = await remove_clan(interaction.client, interaction.guild, sigla)
        if ok:
            await log_action(
                interaction.client,
                interaction.guild,
                "🗑 Clan removido",
                f"{interaction.user.mention} removeu o clan **{sigla}** da lista.",
            )
        await interaction.followup.send(
            f"✅ Clan **{sigla}** removido." if ok else f"Não encontrei o clan **{sigla}**.",
            ephemeral=True,
        )


class PublicationsView(ui.View):
    def __init__(self):
        super().__init__(timeout=900)

    @ui.button(label="Westbound", emoji="🤠", row=0)
    async def announce_westbound(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_modal(AnnouncementModal("westbound"))

    @ui.button(label="Servidor", emoji="🛠️", row=0)
    async def announce_server(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_modal(AnnouncementModal("servidor"))

    @ui.button(label="Aviso importante", emoji="📢", row=0)
    async def announce_notice(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_modal(AnnouncementModal("avisos"))

    @ui.button(label="Publicar notícia", emoji="📰", row=1)
    async def news(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_modal(NewsModal())

    @ui.button(label="Mensagem do bot", emoji="💬", row=1)
    async def bot_message(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_modal(BotMessageModal())

    @ui.button(label="Voltar ao painel", emoji="↩️", row=4)
    async def back(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(embed=_main_embed(), view=PanelView())


class AnnouncementModal(ui.Modal, title="Publicar anúncio"):
    titulo = ui.TextInput(label="Título", max_length=200)
    texto = ui.TextInput(label="Texto", style=discord.TextStyle.paragraph, max_length=4000)

    def __init__(self, tipo: str):
        super().__init__()
        self.tipo = tipo

    async def on_submit(self, interaction: discord.Interaction):
        if not is_approver(interaction.client, interaction.user):
            return await interaction.response.send_message("Apenas a staff pode anunciar.", ephemeral=True)
        announcements = {
            "westbound": ("notif_westbound", "atualizações-west", "🤠 Atualização do Westbound"),
            "servidor": ("notif_servidor", "atualizações-servidor", "🛠 Atualização do servidor"),
            "avisos": ("notif_avisos", "avisos-central", "📢 Aviso importante"),
        }
        role_key, channel_key, header = announcements[self.tipo]
        channel = get_channel(interaction.client, interaction.guild, channel_key)
        role = get_role(interaction.client, interaction.guild, role_key)
        if channel is None or role is None:
            return await interaction.response.send_message("Canal ou cargo de notificação não encontrado.", ephemeral=True)
        await interaction.response.defer(ephemeral=True, thinking=True)
        embed = make_embed(
            f"{header} • {self.titulo.value}",
            self.texto.value.replace("\\n", "\n"),
            color=GOLD,
        )
        try:
            await channel.send(
                content=role.mention,
                embed=embed,
                allowed_mentions=discord.AllowedMentions(roles=[role]),
            )
        except discord.HTTPException as exc:
            log.warning("Falha ao publicar anúncio em %s: %s", channel.name, exc)
            return await interaction.followup.send("❌ Não consegui publicar o anúncio.", ephemeral=True)
        await interaction.followup.send(f"✅ Anúncio publicado em {channel.mention}.", ephemeral=True)
        await log_action(
            interaction.client,
            interaction.guild,
            "📣 Anúncio publicado",
            f"{interaction.user.mention} publicou **{self.titulo.value}** em {channel.mention}.",
        )


class NewsModal(ui.Modal, title="Publicar notícia"):
    titulo = ui.TextInput(label="Título", max_length=200)
    conteudo = ui.TextInput(label="Conteúdo", style=discord.TextStyle.paragraph, max_length=4000)
    imagem_url = ui.TextInput(
        label="URL HTTPS da imagem (opcional)",
        required=False,
        max_length=400,
    )

    async def on_submit(self, interaction: discord.Interaction):
        if not _is_admin(interaction):
            return await interaction.response.send_message("Apenas administradores.", ephemeral=True)
        channel = get_channel(interaction.client, interaction.guild, "noticias")
        if channel is None:
            return await interaction.response.send_message("Canal de notícias não encontrado.", ephemeral=True)
        image_url = self.imagem_url.value.strip()
        if image_url and not image_url.startswith("https://"):
            return await interaction.response.send_message("A imagem precisa usar uma URL HTTPS.", ephemeral=True)
        await interaction.response.defer(ephemeral=True, thinking=True)
        embed = make_embed(
            f"📰 {self.titulo.value}",
            self.conteudo.value.replace("\\n", "\n"),
            color=GOLD,
        )
        if image_url:
            embed.set_image(url=image_url)
        try:
            await channel.send(embed=embed)
        except discord.HTTPException as exc:
            log.warning("Falha ao publicar notícia em %s: %s", channel.name, exc)
            return await interaction.followup.send("❌ Não consegui publicar a notícia.", ephemeral=True)
        await interaction.followup.send(f"✅ Notícia publicada em {channel.mention}.", ephemeral=True)


class BotMessageModal(ui.Modal, title="Mensagem do bot"):
    mensagem = ui.TextInput(label="Mensagem", style=discord.TextStyle.paragraph, max_length=2000)

    async def on_submit(self, interaction: discord.Interaction):
        if not _is_admin(interaction):
            return await interaction.response.send_message("Apenas administradores.", ephemeral=True)
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            await interaction.channel.send(
                self.mensagem.value,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.HTTPException as exc:
            log.warning("Falha ao enviar mensagem em %s: %s", interaction.channel, exc)
            return await interaction.followup.send("❌ Não consegui enviar a mensagem.", ephemeral=True)
        await interaction.followup.send("✅ Mensagem enviada.", ephemeral=True)


def instalar(bot) -> None:
    @app_commands.command(name="painel", description="Abre o painel administrativo da WEST CENTRAL.")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    async def painel(interaction: discord.Interaction):
        if not _is_admin(interaction) and not is_approver(bot, interaction.user):
            return await interaction.response.send_message("Apenas a administração pode abrir o painel.", ephemeral=True)
        await interaction.response.send_message(embed=_main_embed(), view=PanelView(), ephemeral=True)

    bot.tree.add_command(painel)
