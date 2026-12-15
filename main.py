"""WEST CENTRAL — bot do servidor Discord de Westbound (Roblox)."""
from __future__ import annotations

import asyncio
import logging
import os
import sys
from collections import defaultdict

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

import cargos_clan
import convites
import guerra
import painel
import protecao
import xingamentos
from antispam import AntiSpam
from data import BROWN, CATEGORIES, COLOR_KEYS, GENDER_KEYS, GOLD, GREEN, RED, ROLE_NAMES, SEP
from helpers import get_channel, get_role, is_approver, log_action, make_embed, remove_clan
from setup_guild import run_setup
from storage import Store
from views import ClanRegisterView, ColorView, PartnerView, ReviewView, RolesView, VerifyView

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("west")

# True = painel administrativo e /convite registrados no Discord.
COMANDOS_VISIVEIS = True

# Canais extras criados além dos definidos em data.py: (nome-base, emoji)
CANAIS_EXTRAS = (("midias-imagens", "📸"), ("resenha", "💬"))


def data_dir() -> str:
    # No Railway, anexe um Volume: a variável RAILWAY_VOLUME_MOUNT_PATH é definida automaticamente.
    return os.getenv("DATA_DIR") or os.getenv("RAILWAY_VOLUME_MOUNT_PATH") or "data"


async def criar_canais_extras(bot, guild: discord.Guild) -> list[str]:
    """Cria os canais extras que ainda não existem e retorna o relatório."""
    report = []
    for base, emoji in CANAIS_EXTRAS:
        if get_channel(bot, guild, base):
            continue
        nome = f"{emoji}{SEP}{base}"
        try:
            await guild.create_text_channel(nome, reason="Setup WEST CENTRAL")
            report.append(f"Canal criado: {nome}")
        except discord.HTTPException as exc:
            log.warning("Não consegui criar o canal %s: %s", nome, exc)
            report.append(f"Falha ao criar o canal {nome}")
    return report


class WestBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True          # privilegiada: ativar no Developer Portal
        intents.message_content = True  # privilegiada: ativar no Developer Portal (anti-spam)
        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=intents,
            help_command=None,
            allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=True, replied_user=False),
        )
        self.store = Store(data_dir())
        self.antispam = AntiSpam()
        self.setup_locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
        self.target_guild_id = int(os.getenv("GUILD_ID") or 0)
        self._booted = False
        self._tasks: set[asyncio.Task] = set()

    def is_target(self, guild: discord.Guild) -> bool:
        return not self.target_guild_id or guild.id == self.target_guild_id

    async def setup_hook(self):
        # Views persistentes: os botões continuam funcionando depois de reiniciar o bot.
        for view in (VerifyView(), RolesView(), ColorView(), ClanRegisterView(), PartnerView(), ReviewView()):
            self.add_view(view)
        painel.instalar(self)
        protecao.instalar(self)
        cargos_clan.instalar(self)
        convites.instalar(self)
        guerra.instalar(self)
        xingamentos.instalar(self)

        async def so_dono(interaction: discord.Interaction) -> bool:
            if interaction.command and interaction.command.qualified_name == "convite":
                return True  # liberado para todos
            return interaction.user.id == int(os.getenv("OWNER_ID") or 0)

        self.tree.interaction_check = so_dono

    def spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def boot_guild(self, guild: discord.Guild) -> None:
        if not self.is_target(guild):
            return
        try:
            if COMANDOS_VISIVEIS:
                self.tree.copy_global_to(guild=guild)
            else:
                self.tree.clear_commands(guild=guild)
                await self.http.bulk_upsert_global_commands(self.application_id, [])
            await self.tree.sync(guild=guild)
        except discord.HTTPException as exc:
            log.warning("Falha ao sincronizar comandos em %s: %s", guild.name, exc)
        try:
            report = await run_setup(self, guild)
            report = list(report) + await criar_canais_extras(self, guild)
            log.info("Setup de %s: %s", guild.name, " | ".join(report) or "nada a fazer")
        except discord.Forbidden:
            log.error("SEM PERMISSÃO em %s. Convide o bot com a permissão de Administrador e coloque o cargo dele no topo.", guild.name)
        except Exception:
            log.exception("Erro no setup de %s", guild.name)

    async def on_ready(self):
        log.info("Conectado como %s (%s servidor/es)", self.user, len(self.guilds))
        if self._booted:
            return
        self._booted = True
        if COMANDOS_VISIVEIS:
            try:
                await self.http.bulk_upsert_global_commands(self.application_id, [])
            except discord.HTTPException as exc:
                log.warning("Falha ao limpar comandos globais duplicados: %s", exc)
        for guild in self.guilds:
            self.spawn(self.boot_guild(guild))

    async def on_guild_join(self, guild: discord.Guild):
        self.spawn(self.boot_guild(guild))

    # ── Registro de ações administrativas ────────────────────────────────────
    @staticmethod
    async def _executor(guild: discord.Guild, action: discord.AuditLogAction, target_id: int):
        await asyncio.sleep(1.5)  # o audit log demora um instante
        try:
            async for entry in guild.audit_logs(limit=8, action=action):
                if entry.target and entry.target.id == target_id and (discord.utils.utcnow() - entry.created_at).total_seconds() < 20:
                    return entry.user, entry.reason
        except discord.HTTPException:
            pass
        return None, None

    async def on_member_join(self, member: discord.Member):
        if not self.is_target(member.guild):
            return
        await log_action(self, member.guild, "📥 Novo membro entrou",
                         f"{member.mention} (`{member}`) • conta criada <t:{int(member.created_at.timestamp())}:R>", color=GOLD)

    async def on_member_remove(self, member: discord.Member):
        if not self.is_target(member.guild):
            return
        autor, motivo = await self._executor(member.guild, discord.AuditLogAction.kick, member.id)
        if autor:
            await log_action(self, member.guild, "👢 Membro expulso",
                             f"`{member}` foi expulso por {autor.mention}.\nMotivo: {motivo or '—'}", color=RED)
        else:
            await log_action(self, member.guild, "📤 Membro saiu", f"`{member}` saiu do servidor.", color=BROWN)

    async def on_member_ban(self, guild: discord.Guild, user: discord.User):
        if not self.is_target(guild):
            return
        autor, motivo = await self._executor(guild, discord.AuditLogAction.ban, user.id)
        quem = autor.mention if autor else "alguém"
        await log_action(self, guild, "🔨 Membro banido", f"`{user}` foi banido por {quem}.\nMotivo: {motivo or '—'}", color=RED)

    async def on_member_unban(self, guild: discord.Guild, user: discord.User):
        if not self.is_target(guild):
            return
        autor, _ = await self._executor(guild, discord.AuditLogAction.unban, user.id)
        quem = autor.mention if autor else "alguém"
        await log_action(self, guild, "♻️ Banimento removido", f"`{user}` foi desbanido por {quem}.", color=GREEN)

    async def on_member_update(self, before: discord.Member, after: discord.Member):
        # quem dá boost no servidor recebe o cargo Booster automaticamente
        if not self.is_target(after.guild) or before.premium_since == after.premium_since:
            return
        role = get_role(self, after.guild, "booster")
        if role is None:
            return
        try:
            if after.premium_since and role not in after.roles:
                await after.add_roles(role, reason="Boost no servidor")
                await log_action(self, after.guild, "💎 Novo booster", f"{after.mention} impulsionou o servidor.", color=GOLD)
            elif not after.premium_since and role in after.roles:
                await after.remove_roles(role, reason="Boost removido")
        except discord.HTTPException:
            pass

    async def on_guild_channel_delete(self, channel):
        if not self.is_target(channel.guild):
            return
        autor, _ = await self._executor(channel.guild, discord.AuditLogAction.channel_delete, channel.id)
        quem = autor.mention if autor else "alguém"
        await log_action(self, channel.guild, "🗑 Canal apagado", f"`#{channel.name}` foi apagado por {quem}.", color=RED)

    async def on_guild_role_delete(self, role: discord.Role):
        if not self.is_target(role.guild):
            return
        autor, _ = await self._executor(role.guild, discord.AuditLogAction.role_delete, role.id)
        quem = autor.mention if autor else "alguém"
        await log_action(self, role.guild, "🗑 Cargo apagado", f"O cargo `{role.name}` foi apagado por {quem}.", color=RED)

    async def on_message(self, message: discord.Message):
        if message.author.bot or message.guild is None or not self.is_target(message.guild):
            return
        try:
            await self.antispam.check(self, message)
        except Exception:
            log.exception("Erro no anti-spam")


# ── Comandos de barra (opcionais; tudo funciona sozinho sem eles) ────────────
class WestGroup(app_commands.Group):
    def __init__(self):
        super().__init__(
            name="west", description="Administração da WEST CENTRAL", guild_only=True,
            default_permissions=discord.Permissions(administrator=True),
        )

    @app_commands.command(name="setup", description="Cria o que estiver faltando (cargos, canais e painéis).")
    @app_commands.describe(atualizar_mensagens="Reedita os painéis já publicados com a versão mais nova")
    async def setup_cmd(self, interaction: discord.Interaction, atualizar_mensagens: bool = False):
        if not interaction.user.guild_permissions.administrator:
            return await interaction.response.send_message("Apenas administradores.", ephemeral=True)
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            report = await run_setup(interaction.client, interaction.guild, refresh=atualizar_mensagens)
            report = list(report) + await criar_canais_extras(interaction.client, interaction.guild)
        except discord.Forbidden:
            return await interaction.followup.send("❌ Sem permissão. Dê **Administrador** ao bot e suba o cargo dele para o topo.", ephemeral=True)
        await interaction.followup.send("✅ Configuração verificada.\n" + ("\n".join(report) or "Tudo já estava no lugar."), ephemeral=True)

    @app_commands.command(name="remover_clan", description="Tira um clan da lista de opções da verificação (ex.: clan desfeito).")
    @app_commands.describe(sigla="Sigla do clan, por exemplo TSV")
    async def remover_clan_cmd(self, interaction: discord.Interaction, sigla: str):
        if not interaction.user.guild_permissions.administrator:
            return await interaction.response.send_message("Apenas administradores.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        ok = await remove_clan(interaction.client, interaction.guild, sigla)
        if ok:
            await log_action(interaction.client, interaction.guild, "🗑 Clan removido", f"{interaction.user.mention} removeu o clan **{sigla.upper()}** da lista.")
        await interaction.followup.send(f"✅ Clan **{sigla.upper()}** removido." if ok else f"Não encontrei nenhum clan com a sigla **{sigla.upper()}**.", ephemeral=True)

    @app_commands.command(
        name="ver_avisos",
        description="Consulta quantos avisos de xingamento um membro tem.",
    )
    @app_commands.describe(membro="Membro cujos avisos serão consultados")
    async def ver_avisos_cmd(self, interaction: discord.Interaction, membro: discord.Member):
        if not is_approver(interaction.client, interaction.user):
            return await interaction.response.send_message(
                "Apenas moderadores, administradores ou aprovadores podem usar este comando.",
                ephemeral=True,
            )

        avisos = xingamentos.consultar_avisos(
            interaction.client,
            interaction.guild.id,
            membro.id,
        )
        await interaction.response.send_message(
            f"📊 {membro.mention} tem **{avisos}/{xingamentos.LIMITE - 1}** "
            "aviso(s) de xingamento registrado(s).",
            ephemeral=True,
        )

    @app_commands.command(
        name="remover_xingamento",
        description="Remove aviso(s) de xingamento de um membro.",
    )
    @app_commands.describe(
        membro="Membro que terá o aviso removido",
        quantidade="Quantos avisos remover (0 remove todos)",
        tirar_mute="Também remove o mute ativo se o membro estiver silenciado",
    )
    async def remover_xingamento_cmd(
        self,
        interaction: discord.Interaction,
        membro: discord.Member,
        quantidade: app_commands.Range[int, 0, 50] = 1,
        tirar_mute: bool = False,
    ):
        if not is_approver(interaction.client, interaction.user):
            return await interaction.response.send_message(
                "Apenas moderadores, administradores ou aprovadores podem usar este comando.",
                ephemeral=True,
            )

        await interaction.response.defer(ephemeral=True)
        removidos, mute_removido = await xingamentos.remover_aviso(
            interaction.client,
            interaction.guild,
            membro.id,
            quantidade=quantidade,
            remover_mute=tirar_mute,
        )

        if not removidos and not mute_removido:
            return await interaction.followup.send(
                f"ℹ️ {membro.mention} não tinha avisos de xingamento registrados.",
                ephemeral=True,
            )

        partes = []
        if removidos:
            partes.append(f"**{removidos}** aviso(s) removido(s)")
        if mute_removido:
            partes.append("mute removido")

        await log_action(
            interaction.client,
            interaction.guild,
            "🧹 Aviso de xingamento removido",
            f"{interaction.user.mention} aplicou ({', '.join(partes)}) para {membro.mention}.",
            color=GREEN,
        )
        await interaction.followup.send(
            f"✅ {membro.mention}: {', '.join(partes)}.",
            ephemeral=True,
        )

    @app_commands.command(
        name="desverificar_todos",
        description="Remove verificação e reseta apelidos para todos refazerem a verificação.",
    )
    @app_commands.describe(
        confirmar="Digite CONFIRMAR para executar",
        limpar_cargos_extras="Também remove cargos de cor, gênero, orientação e notificações (padrão: True)",
        incluir_staff="Também desverifica Moderador/Administrador (padrão: False)",
    )
    async def desverificar_todos_cmd(
        self,
        interaction: discord.Interaction,
        confirmar: str,
        limpar_cargos_extras: bool = True,
        incluir_staff: bool = False,
    ):
        if not interaction.user.guild_permissions.administrator:
            return await interaction.response.send_message("Apenas administradores.", ephemeral=True)
        if confirmar.strip().upper() != "CONFIRMAR":
            return await interaction.response.send_message(
                "⚠️ Para confirmar, rode o comando preenchendo `confirmar` com **CONFIRMAR**.",
                ephemeral=True,
            )

        bot, guild = interaction.client, interaction.guild
        membro_role = get_role(bot, guild, "membro")
        if membro_role is None:
            return await interaction.response.send_message("❌ Cargo **Membro** não encontrado.", ephemeral=True)

        await interaction.response.defer(ephemeral=True, thinking=True)

        # Cargos que serão removidos para deixar o usuário zerado como recém-chegado
        keys_para_remover = {"membro"}
        if limpar_cargos_extras:
            keys_para_remover.update(GENDER_KEYS)
            keys_para_remover.update(COLOR_KEYS)
            keys_para_remover.update({
                "heterossexual", "homossexual", "bissexual", "pansexual", "assexual",
                "notif_westbound", "notif_servidor", "notif_avisos",
            })

        roles_remover = {
            r for r in (get_role(bot, guild, k) for k in keys_para_remover) if r is not None
        }

        me = guild.me
        desverificados = 0
        pulados = 0
        falhas = 0

        for member in guild.members:
            if member.bot or member.id == guild.owner_id:
                pulados += 1
                continue
            if not incluir_staff and is_approver(bot, member):
                pulados += 1
                continue
            if me and member.top_role >= me.top_role:
                falhas += 1
                continue

            cargos_atuais = [r for r in member.roles if r in roles_remover]
            precisa_nick = member.nick is not None

            if not cargos_atuais and not precisa_nick:
                pulados += 1
                continue

            try:
                if cargos_atuais:
                    await member.remove_roles(*cargos_atuais, reason="Reset de verificação em massa — WEST CENTRAL")
                if precisa_nick:
                    await member.edit(nick=None, reason="Reset de verificação em massa — WEST CENTRAL")
                desverificados += 1
                await asyncio.sleep(0.35)  # evita rate limit do Discord
            except discord.HTTPException:
                falhas += 1

        await log_action(
            bot,
            guild,
            "🔄 Reset de verificação executado",
            f"{interaction.user.mention} resetou a verificação de **{desverificados}** membro(s) "
            f"(pulados: {pulados} • falhas: {falhas}).",
            color=GOLD,
        )
        await interaction.followup.send(
            f"✅ Reset concluído!\n"
            f"• **Desverificados:** {desverificados}\n"
            f"• **Pulados (bots/staff/já sem verificação):** {pulados}\n"
            f"• **Falhas (hierarquia/permissão):** {falhas}",
            ephemeral=True,
        )

    @app_commands.command(name="status", description="Mostra o que está configurado e o que falta.")
    async def status_cmd(self, interaction: discord.Interaction):
        bot, guild = interaction.client, interaction.guild
        roles_falt = [name for key, name in ROLE_NAMES.items() if get_role(bot, guild, key) is None]
        chans_falt = [base for cat in CATEGORIES for base, *_ in cat["channels"] if get_channel(bot, guild, base) is None]
        linhas = [
            f"🎭 Cargos: **{len(ROLE_NAMES) - len(roles_falt)}/{len(ROLE_NAMES)}**",
            f"💬 Canais: **{sum(len(c['channels']) for c in CATEGORIES) - len(chans_falt)}/{sum(len(c['channels']) for c in CATEGORIES)}**",
        ]
        if roles_falt:
            linhas.append("Faltam cargos: " + ", ".join(roles_falt[:15]))
        if chans_falt:
            linhas.append("Faltam canais: " + ", ".join(chans_falt))
        if not roles_falt and not chans_falt:
            linhas.append("✅ Tudo configurado.")
        await interaction.response.send_message("\n".join(linhas), ephemeral=True)


bot = WestBot()

ANUNCIOS = {
    "westbound": ("notif_westbound", "atualizações-west", "🤠 Atualização do Westbound"),
    "servidor": ("notif_servidor", "atualizações-servidor", "🛠 Atualização do servidor"),
    "avisos": ("notif_avisos", "avisos-central", "📢 Aviso importante"),
}


@app_commands.describe(tipo="Tipo de anúncio", titulo="Título", texto="Texto do anúncio")
@app_commands.choices(tipo=[
    app_commands.Choice(name="Atualização do Westbound", value="westbound"),
    app_commands.Choice(name="Atualização do servidor", value="servidor"),
    app_commands.Choice(name="Aviso importante", value="avisos"),
])
@app_commands.guild_only()
@app_commands.default_permissions(administrator=True)
async def anunciar(interaction: discord.Interaction, tipo: app_commands.Choice[str], titulo: str, texto: str):
    if not is_approver(bot, interaction.user):
        return await interaction.response.send_message("Apenas Moderador, Administrador ou Pires.", ephemeral=True)
    role_key, canal_base, cabecalho = ANUNCIOS[tipo.value]
    canal, role = get_channel(bot, interaction.guild, canal_base), get_role(bot, interaction.guild, role_key)
    if canal is None or role is None:
        return await interaction.response.send_message("Canal ou cargo de notificação não encontrado.", ephemeral=True)
    embed = make_embed(f"{cabecalho} • {titulo}", texto.replace("\\n", "\n"), color=GOLD)
    await canal.send(content=role.mention, embed=embed, allowed_mentions=discord.AllowedMentions(roles=[role]))
    await interaction.response.send_message(f"✅ Anúncio publicado em {canal.mention}.", ephemeral=True)
    await log_action(bot, interaction.guild, "📣 Anúncio publicado", f"{interaction.user.mention} publicou **{titulo}** em {canal.mention}.")


@app_commands.describe(titulo="Título", conteudo="Texto da notícia (use \\n para pular linha)", imagem="Imagem (opcional)")
@app_commands.guild_only()
@app_commands.default_permissions(administrator=True)
async def noticia(
    interaction: discord.Interaction,
    titulo: app_commands.Range[str, 1, 200],
    conteudo: app_commands.Range[str, 1, 4000],
    imagem: discord.Attachment | None = None,
):
    if not interaction.user.guild_permissions.administrator:
        return await interaction.response.send_message("Apenas administradores.", ephemeral=True)
    canal = get_channel(bot, interaction.guild, "noticias")
    if canal is None:
        return await interaction.response.send_message("Canal de notícias não encontrado.", ephemeral=True)
    if imagem and not (imagem.content_type or "").startswith("image/"):
        return await interaction.response.send_message("O anexo precisa ser uma imagem.", ephemeral=True)

    await interaction.response.defer(ephemeral=True)
    embed = make_embed(f"📰 {titulo}", conteudo.replace("\\n", "\n"), color=GOLD)
    extra = {}
    if imagem:
        nome = "noticia" + os.path.splitext(imagem.filename)[1].lower()
        extra["file"] = await imagem.to_file(filename=nome)
        embed.set_image(url=f"attachment://{nome}")
    await canal.send(embed=embed, **extra)
    await interaction.followup.send(f"✅ Notícia publicada em {canal.mention}.", ephemeral=True)


@bot.tree.error
async def on_tree_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    log.exception("Erro em comando", exc_info=error)
    msg = "Algo deu errado. Tente de novo em instantes."
    if interaction.response.is_done():
        await interaction.followup.send(msg, ephemeral=True)
    else:
        await interaction.response.send_message(msg, ephemeral=True)


if __name__ == "__main__":
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        sys.exit("❌ Defina a variável de ambiente DISCORD_TOKEN (veja o README).")
    bot.run(token, log_handler=None)
