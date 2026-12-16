"""Mensagens iniciais (painéis) que o bot publica sozinho nos canais certos."""
from __future__ import annotations

import os
import discord

from data import BEIGE, BROWN, COLORS, FOOTER, GOLD, LINE, RULES
from helpers import get_channel, get_channel_lang, make_embed
from views import ClanRegisterView, ClanRoleView, ColorView, RolesView, VerifyView

ORANGE = 0xE67E22


def footer_for(label: str) -> str:
    return f"{FOOTER} • {label}"


def _mention(bot, guild, base: str) -> str:
    ch = get_channel(bot, guild, base)
    return ch.mention if ch else f"#{base}"


def build_rules(bot, guild):
    texto = "\n\n".join(f"**{i}. {titulo}**\n{desc}" for i, (titulo, desc) in enumerate(RULES, 1))
    embed = make_embed(
        "📜 REGRAS DA WEST CENTRAL",
        f"{LINE}\nBem-vindo(a), forasteiro! Aqui vale a lei do velho oeste — com educação. 🤠\n{LINE}\n\n{texto}\n\n{LINE}\n"
        f"✅ Concordou? Vá até {_mention(bot, guild, 'verificar-se')} e clique em **VERIFICAR-SE**.",
        color=GOLD, footer=footer_for("Regras"),
    )
    return embed, None


def build_verify(bot, guild):
    def regras(lang: str) -> str:
        ch = get_channel_lang(bot, guild, "regras-west", lang)
        return ch.mention if ch else "#regras-west"

    embed = make_embed(
        "🔐 PORTÃO DA CIDADE • CITY GATE • PUERTA DE LA CIUDAD",
        f"{LINE}\n"
        "🇧🇷 **Português** — Seja bem-vindo(a) à **WEST CENTRAL**, a central da comunidade de **Westbound**! 🤠\n"
        f"**1.** Leia as regras em {regras('pt')}\n"
        "**2.** Clique em **VERIFICAR-SE** 🇧🇷 abaixo — esse botão também define seu idioma\n"
        "**3.** Informe como quer ser chamado e, se tiver, a sigla do seu clan\n"
        "**4.** Escolha seus cargos e a cor do seu nome\n\n"
        "🇺🇸 **English** — Welcome to **WEST CENTRAL**, the **Westbound** community hub! 🤠\n"
        f"**1.** Read the rules in {regras('en')}\n"
        "**2.** Click **VERIFY** 🇺🇸 below — this button also sets your language\n"
        "**3.** Tell us what to call you and, if you have one, your clan tag\n"
        "**4.** Pick your roles and your name color\n\n"
        "🇪🇸 **Español** — ¡Bienvenido(a) a **WEST CENTRAL**, la central de la comunidad de **Westbound**! 🤠\n"
        f"**1.** Lee las reglas en {regras('es')}\n"
        "**2.** Pulsa **VERIFICARSE** 🇪🇸 abajo — este botón también define tu idioma\n"
        "**3.** Dinos cómo quieres que te llamemos y, si tienes, la sigla de tu clan\n"
        "**4.** Elige tus roles y el color de tu nombre\n\n"
        f"{LINE}",
        color=GOLD, footer=footer_for("Verificação"),
    )
    return embed, VerifyView()


def build_roles(bot, guild):
    embed = make_embed(
        "🎭 ESCOLHA SEUS CARGOS",
        f"{LINE}\nClique nos botões para **adicionar** o cargo. Clique de novo para **remover**.\n{LINE}\n\n"
        "**👤 Gênero** *(escolha um)*\n👨 Homem • 👩 Mulher\n\n"
        "**🏳️‍🌈 Orientação sexual** *(opcional)*\n💙 Heterossexual • 🌈 Homossexual • 💖 Bissexual • 💛 Pansexual • 🖤 Assexual\n\n"
        "**🔔 Notificações**\n🤠 Atualizações do Westbound\n🛠 Atualizações do servidor\n📢 Avisos importantes\n\n"
        "**🔞 +18**\nClique apenas se você tiver 18 anos ou mais. O cargo libera o canal **Conversa liberada**.\n\n"
        "**🌐 Idioma / Language / Idioma** *(escolha um — define quais canais você vê)*\n🇧🇷 Português • 🇺🇸 English • 🇪🇸 Español",
        color=BEIGE, footer=footer_for("Cargos"),
    )
    return embed, RolesView()


def build_colors(bot, guild):
    lista = " • ".join(f"{emoji} {nome}" for _, nome, _, emoji in COLORS)
    embed = make_embed(
        "🎨 ESCOLHA A COR DO SEU NOME",
        f"{LINE}\nEscolha uma das **30 cores** nos menus abaixo. Você pode ter **uma cor por vez**: "
        f"ao escolher outra, a anterior sai automaticamente. Use o botão **Remover minha cor** para voltar ao padrão.\n{LINE}\n\n{lista}",
        color=BROWN, footer=footer_for("Cores"),
    )
    return embed, ColorView()


def build_clan(bot, guild):
    embed = make_embed(
        "🏰 REGISTRO DE CLANS",
        f"{LINE}\nTem um clan no Westbound? Registre-o na **WEST CENTRAL**!\n\n"
        "Clique em **REGISTRAR MEU CLAN** e preencha o formulário (2 etapas):\n"
        "• Nome e sigla (1 a 5 letras)\n• Nick do líder e do co-líder\n• Descrição e vantagens do clan\n\n"
        f"A administração vai analisar. Se aprovado, seu clan será divulgado em {_mention(bot, guild, 'clans-anuncios')} "
        f"e você recebe o cargo **Clan Lider**.\n{LINE}",
        color=GOLD, footer=footer_for("Registro de Clans"),
    )
    return embed, ClanRegisterView()


def build_clan_roles(bot, guild):
    embed = make_embed(
        "🏰 ESCOLHA SEU CLAN",
        f"{LINE}\nSelecione um clan aprovado no botão abaixo.\n"
        "O bot atribui o cargo do clan e atualiza seu apelido para `SIGLA | Seu nome`.\n"
        "Escolher outro clan troca o cargo anterior.\n"
        f"{LINE}",
        color=GOLD, footer=footer_for("Cargos de Clan"),
    )
    return embed, ClanRoleView()


def build_mobile_opt(bot, guild):
    embed = make_embed(
        "📱・OTIMIZAÇÃO MOBILE | WESTBOUND",
        f"{LINE}\n"
        "⚙️ **COMO OTIMIZAR SEU WESTBOUND NO MOBILE**\n\n"
        "Siga o tutorial abaixo para aumentar o FPS, reduzir travamentos e deixar o jogo mais fluido:\n\n"
        "**1️⃣ — ENTRE NAS CONFIGURAÇÕES**\n"
        "Abra o Westbound e toque em **Settings** no menu lateral, conforme mostrado na primeira imagem.\n\n"
        "**2️⃣ — AJUSTE AS OPÇÕES GRÁFICAS**\n"
        "Na janela de **Settings**, deixe as opções exatamente como na segunda imagem:\n"
        "• **Sun Shadows:** `Off`\n"
        "• **Light Shadows:** `Off`\n"
        "• **Simple Materials:** `On`\n\n"
        "**3️⃣ — PRONTO!**\n"
        "Feche o menu no **X**, volte ao jogo e aproveite o desempenho melhorado.\n"
        f"{LINE}",
        color=ORANGE,
        footer="🌵 WEST CENTRAL ・ Dicas e técnicas de Westbound.",
    )
    return embed, None


def get_panel_files(canal_base: str) -> list[discord.File]:
    """Anexa as imagens do tutorial mobile na ordem correta (menu -> configurações)."""
    if canal_base != "otimizacao-mobile":
        return []
    paths = [
        ("assetsmobile_menu.png", "1_settings_menu.png"),
        ("assetsmobile_settings.png", "2_settings_opcoes.png"),
    ]
    files = []
    for path, filename in paths:
        if os.path.isfile(path):
            files.append(discord.File(path, filename=filename))
    return files


PANELS = [
    ("regras-west", "Regras", build_rules),
    ("verificar-se", "Verificação", build_verify),
    ("escolher-cargos", "Cargos", build_roles),
    ("escolher-cor", "Cores", build_colors),
    ("registrar-clan", "Registro de Clans", build_clan),
    ("clan-cargo", "Cargos de Clan", build_clan_roles),
    ("otimizacao-mobile", "Otimização Mobile", build_mobile_opt),
]
