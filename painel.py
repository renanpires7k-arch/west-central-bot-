"""Painel administrativo interativo para substituir os comandos de barra."""
from __future__ import annotations

import asyncio
import logging

import discord
from discord import app_commands, ui

import convites
from data import (
    CATEGORIES, COLOR_KEYS, GOLD, GENDER_KEYS, LANG_KEYS, ROLE_NAMES,
)
from helpers import get_channel, get_role, is_approver, list_clans, log_action, make_embed, remove_clan
from setup_guild import run_setup

log = logging.getLogger("west")


def _main_embed() -> discord.Embed:
    return make_embed(
        "🧭 PAINEL DA WEST CENTRAL",
        "Use os botões para acessar as ferramentas administrativas.\n\n"
        "**Moderação:** resetar verificações.\n"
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


def _is_admin(interaction: discord.Interaction) -> bool:
    return interaction.user.guild_permissions.administrator


class PanelView(ui.View):
    def __init__(self):
        super().__init__(timeout=900)

    @ui.button(label="Moderação", emoji="🛡️", row=0)
    async def moderation(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(
            embed=make_embed("🛡️ MODERAÇÃO", "Gerencie verificações.", color=GOLD),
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

    keys = {"membro", "adulto", *LANG_KEYS}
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

    @ui.button(label="Selecionar clan para remover", emoji="🗑️", style=discord.ButtonStyle.danger, row=0)
    async def remove(self, interaction: discord.Interaction, button: ui.Button):
        if not _is_admin(interaction):
            return await interaction.response.send_message("Apenas administradores.", ephemeral=True)
        clans = await _clans_removiveis(interaction.client, interaction.guild)
        if not clans:
            return await interaction.response.edit_message(
                embed=make_embed("🏰 CLANS", "Não há clans registrados para remover.", color=GOLD),
                view=self,
            )
        view = ClanRemovalView(clans)
        await interaction.response.edit_message(
            embed=view.embed(),
            view=view,
        )

    @ui.button(label="Voltar ao painel", emoji="↩️", row=4)
    async def back(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(embed=_main_embed(), view=PanelView())


async def _clans_removiveis(bot, guild: discord.Guild) -> list[tuple[str, dict]]:
    clans = await list_clans(bot, guild)
    return sorted(
        ((sigla, info) for sigla, info in clans.items() if info.get("tipo") == "clan"),
        key=lambda item: item[0],
    )


class ClanRemovalSelect(ui.Select):
    def __init__(self, clans: list[tuple[str, dict]], page: int):
        start = page * 25
        options = [
            discord.SelectOption(
                label=f"[{sigla}] {info.get('nome', sigla)}"[:100],
                value=sigla,
                description="Remover este clan da lista",
                emoji="🏰",
            )
            for sigla, info in clans[start:start + 25]
        ]
        super().__init__(
            placeholder="Escolha o clan que deseja remover",
            min_values=1,
            max_values=1,
            options=options,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        if not _is_admin(interaction):
            return await interaction.response.send_message("Apenas administradores.", ephemeral=True)

        sigla = self.values[0]
        await interaction.response.defer()
        ok, falhas = await remove_clan(interaction.client, interaction.guild, sigla)
        if not ok:
            clans = await _clans_removiveis(interaction.client, interaction.guild)
            view = ClanRemovalView(clans) if clans else ClanView()
            embed = view.embed() if isinstance(view, ClanRemovalView) else make_embed(
                "🏰 CLANS", "Não há clans registrados para remover.", color=GOLD,
            )
            content = f"ℹ️ O clan **{sigla}** não está mais registrado."
            if falhas:
                await log_action(
                    interaction.client,
                    interaction.guild,
                    "⚠️ Limpeza do clan incompleta",
                    f"{interaction.user.mention} tentou remover **{sigla}**: {'; '.join(falhas)}",
                )
                content = (
                    f"⚠️ **{sigla}** saiu das opções, mas a limpeza não terminou. "
                    f"Selecione-o novamente para tentar: {'; '.join(falhas)}"
                )
            return await interaction.edit_original_response(
                content=content,
                embed=embed,
                view=view,
            )

        await log_action(
            interaction.client,
            interaction.guild,
            "🗑 Clan removido",
            f"{interaction.user.mention} removeu o clan **{sigla}** da lista."
            + (f" Falhas na limpeza: {'; '.join(falhas)}" if falhas else ""),
        )
        clans = await _clans_removiveis(interaction.client, interaction.guild)
        if clans:
            view = ClanRemovalView(clans)
            embed = view.embed()
        else:
            view = ClanView()
            embed = make_embed("🏰 CLANS", "Todos os clans foram removidos.", color=GOLD)
        await interaction.edit_original_response(
            content=f"✅ Clan **{sigla}** removido. Selecione outro para continuar.",
            embed=embed,
            view=view,
        )


class ClanRemovalPageButton(ui.Button):
    def __init__(self, label: str, delta: int):
        super().__init__(label=label, style=discord.ButtonStyle.secondary, row=1)
        self.delta = delta

    async def callback(self, interaction: discord.Interaction):
        view: ClanRemovalView = self.view
        pages = (len(view.clans) + 24) // 25
        page = (view.page + self.delta) % pages
        updated = ClanRemovalView(view.clans, page)
        await interaction.response.edit_message(embed=updated.embed(), view=updated)


class ClanRemovalView(ui.View):
    def __init__(self, clans: list[tuple[str, dict]], page: int = 0):
        super().__init__(timeout=900)
        self.clans = clans
        self.page = page
        self.add_item(ClanRemovalSelect(clans, page))
        if len(clans) > 25:
            self.add_item(ClanRemovalPageButton("Página anterior", -1))
            self.add_item(ClanRemovalPageButton("Próxima página", 1))
        self.add_item(BackToClansButton())

    def embed(self) -> discord.Embed:
        pages = (len(self.clans) + 24) // 25
        return make_embed(
            "🗑️ REMOVER CLAN",
            "Selecione um clan para removê-lo da lista de clans registrados.\n"
            f"Página **{self.page + 1}/{pages}**.",
            color=GOLD,
        )


class BackToClansButton(ui.Button):
    def __init__(self):
        super().__init__(label="Voltar", emoji="↩️", style=discord.ButtonStyle.secondary, row=4)

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.edit_message(
            embed=make_embed("🏰 CLANS", "Selecione um clan registrado para removê-lo.", color=GOLD),
            view=ClanView(),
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
