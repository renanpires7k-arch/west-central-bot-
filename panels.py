"""Mensagens iniciais (painéis) que o bot publica sozinho nos canais certos."""
from __future__ import annotations

import os
import discord

from data import BEIGE, BROWN, COLORS, FOOTER, GOLD, LINE, RULES
from helpers import get_channel, make_embed
from views import ClanRegisterView, ColorView, PartnerView, RolesView, VerifyView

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
    embed = make_embed(
        "🔐 PORTÃO DA CIDADE • VERIFICAÇÃO",
        f"{LINE}\nSeja bem-vindo(a) à **WEST CENTRAL**, a central da comunidade de **Westbound**! 🤠\n\n"
        f"Para entrar na cidade e liberar todos os canais:\n\n"
        f"**1.** Leia as regras em {_mention(bot, guild, 'regras-west')}\n"
        f"**2.** Clique no botão **VERIFICAR-SE** logo abaixo\n"
        f"**3.** Informe **como quer ser chamado** e, se tiver, a **sigla do seu clan**\n"
        f"**4.** Seu apelido será atualizado automaticamente (`SIGLA | Nome` quando houver sigla)\n"
        f"**5.** Escolha seus cargos e a cor do seu nome\n\n{LINE}",
        color=GOLD, footer=footer_for("Verificação"),
    )
    return embed, VerifyView()


def build_roles(bot, guild):
    embed = make_embed(
        "🎭 ESCOLHA SEUS CARGOS",
        f"{LINE}\nClique nos botões para **adicionar** o cargo. Clique de novo para **remover**.\n{LINE}\n\n"
        "**👤 Gênero** *(escolha um)*\n👨 Homem • 👩 Mulher\n\n"
        "**🏳️‍🌈 Orientação sexual** *(opcional)*\n🌈 Homossexual • 💖 Bissexual • 💛 Pansexual • 🖤 Assexual\n\n"
        "**🔔 Notificações**\n🤠 Atualizações do Westbound\n🛠 Atualizações do servidor\n📢 Avisos importantes",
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


def build_clan_partner(bot, guild):
    anuncios = _mention(bot, guild, "clans-anuncios")
    embed = make_embed(
        "🤝 CLANS E PARCERIAS",
        f"{LINE}\n**🏰 Registrar clan**\n"
        "Clique em **REGISTRAR MEU CLAN** e preencha o formulário (2 etapas): nome, sigla, líder, co-líder, "
        "descrição e vantagens. Se aprovado, você recebe o cargo **Clan Lider**.\n\n"
        "**🤝 Parceria**\n"
        "Clique em **COMEÇAR PARCERIA** e informe os dados do seu clan. Se aprovada, você recebe o cargo **Parceiro**.\n\n"
        f"A administração analisa os pedidos e divulga os aprovados em {anuncios}.\n{LINE}",
        color=GOLD, footer=footer_for("Clans e Parcerias"),
    )
    view = ClanRegisterView()
    view.add_item(PartnerView().children[0])
    return embed, view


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
    ("clans-e-parcerias", "Clans e Parcerias", build_clan_partner),
    ("otimizacao-mobile", "Otimização Mobile", build_mobile_opt),
]
