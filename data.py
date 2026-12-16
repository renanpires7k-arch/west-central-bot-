"""Definições do servidor WEST CENTRAL: cargos, cores, categorias, canais e regras."""
import discord

# ── Identidade visual (velho oeste) ──────────────────────────────────────────
GOLD = 0xD4AF37
BROWN = 0x6B4423
BEIGE = 0xE8D8B0
DARK = 0x1A1209
RED = 0x8B1E1E
GREEN = 0x4F7942

FOOTER = "WEST CENTRAL • Westbound"
LINE = "━━━━━━━━━━━━━━━━━━━━━━"
SEP = "┃"  # separador entre emoji e nome do canal
COLOR_PREFIX = "◦ "  # nome discreto dos cargos de cor


def _role(key, name, color=0, perms=None, hoist=False, mentionable=False):
    return dict(
        key=key,
        name=name,
        color=color,
        perms=perms or discord.Permissions.none(),
        hoist=hoist,
        mentionable=mentionable,
    )


# ── Cargos (ordem da hierarquia: do mais alto para o mais baixo) ─────────────
# Os cargos de COR ficam logo abaixo da staff (para a cor escolhida aparecer no
# nome) mas ACIMA dos demais, e a staff fica acima deles para a moderação
# funcionar (um moderador só pode punir quem está abaixo dele na hierarquia).
SEPARATOR_DEFS = [
    _role("sep_staff", "━━━━ STAFF ━━━━", hoist=True),
    _role("sep_colors", "━━━━ CORES ━━━━", hoist=True),
    _role("sep_clans", "━━━━ CLANS ━━━━", hoist=True),
    _role("sep_members", "━━━━ MEMBROS ━━━━", hoist=True),
]

STAFF_ROLES = [
    _role("pires", "• Pires •", 0xD4AF37, discord.Permissions(administrator=True), hoist=True),
    _role(
        "admin", "Administrador", 0xB22222,
        discord.Permissions(
            manage_guild=True, manage_roles=True, manage_channels=True, kick_members=True,
            ban_members=True, manage_messages=True, moderate_members=True, manage_nicknames=True,
            view_audit_log=True, mention_everyone=True, manage_threads=True,
        ),
        hoist=True,
    ),
    _role(
        "mod", "Moderador", 0x8B5A2B,
        discord.Permissions(
            kick_members=True, ban_members=True, manage_messages=True, moderate_members=True,
            manage_nicknames=True, view_audit_log=True, manage_threads=True,
        ),
        hoist=True,
    ),
    _role(
        "ajudante", "Ajudante", 0xC2A878,
        discord.Permissions(manage_messages=True, moderate_members=True),
        hoist=True,
    ),
]

# slug, nome, hex, emoji
COLORS = [
    ("vermelho", "Vermelho", 0xE53935, "🔴"),
    ("vermelho_escuro", "Vermelho escuro", 0x8B0000, "🟥"),
    ("laranja", "Laranja", 0xFF7A00, "🟠"),
    ("laranja_claro", "Laranja claro", 0xFFB366, "🟧"),
    ("amarelo", "Amarelo", 0xFFE600, "🟡"),
    ("dourado", "Dourado", 0xD4AF37, "🌟"),
    ("verde", "Verde", 0x2ECC71, "🟢"),
    ("verde_limao", "Verde limão", 0xA4DE02, "🍏"),
    ("verde_escuro", "Verde escuro", 0x0B6623, "🟩"),
    ("ciano", "Ciano", 0x00E5FF, "💎"),
    ("turquesa", "Turquesa", 0x30D5C8, "🌊"),
    ("azul_claro", "Azul claro", 0x7EC8FF, "🩵"),
    ("azul", "Azul", 0x1E6FFF, "🔵"),
    ("azul_escuro", "Azul escuro", 0x0033A0, "🟦"),
    ("azul_marinho", "Azul marinho", 0x000080, "⚓"),
    ("roxo", "Roxo", 0x8E44AD, "🟣"),
    ("roxo_escuro", "Roxo escuro", 0x3E1A6B, "🟪"),
    ("lilas", "Lilás", 0xD8B4E2, "🔮"),
    ("magenta", "Magenta", 0xFF00FF, "💜"),
    ("rosa", "Rosa", 0xF48FB1, "🌸"),
    ("rosa_claro", "Rosa claro", 0xFFD1DC, "🎀"),
    ("rosa_pink", "Rosa pink", 0xFF1493, "💗"),
    ("marrom", "Marrom", 0x8B4513, "🟤"),
    ("marrom_claro", "Marrom claro", 0xC19A6B, "🟫"),
    ("cinza", "Cinza", 0x808080, "🩶"),
    ("cinza_escuro", "Cinza escuro", 0x404040, "⚫"),
    ("prata", "Prata", 0xC0C0C0, "🪙"),
    ("branco", "Branco", 0xFFFFFF, "⚪"),
    ("preto", "Preto", 0x010101, "⬛"),  # 0x000000 seria "sem cor" no Discord
    ("lavanda", "Lavanda", 0xB57EDC, "💮"),
]

COLOR_DEFS = [_role(f"cor_{s}", f"{COLOR_PREFIX}{n}", c) for s, n, c, _ in COLORS]

CLAN_ROLES = [
    _role("clan_lider", "Clan Lider", 0xA0522D, hoist=True),
    _role("sub_lider", "Sub Lider", 0xCD853F, hoist=True),
    _role("parceiro", "Parceiro", 0x6B8E23, hoist=True),
]

MEMBER_ROLES = [
    _role("vip", "VIP", 0xFFD700, hoist=True),
    _role("booster", "Booster", 0xF47FFF, hoist=True),
    _role("membro", "Membro", 0xD2B48C),
    _role("lang_pt", "Português", 0x2ECC71),
    _role("lang_en", "English", 0x3498DB),
    _role("lang_es", "Español", 0xE74C3C),
    _role("adulto", "+18", 0x9B59B6),
    _role("homem", "Homem"),
    _role("mulher", "Mulher"),
    _role("heterossexual", "Heterossexual"),
    _role("homossexual", "Homossexual"),
    _role("bissexual", "Bissexual"),
    _role("pansexual", "Pansexual"),
    _role("assexual", "Assexual"),
    _role("notif_westbound", "Notif • Westbound", mentionable=True),
    _role("notif_servidor", "Notif • Servidor", mentionable=True),
    _role("notif_avisos", "Notif • Avisos", mentionable=True),
]

ALL_ROLE_DEFS = (
    [SEPARATOR_DEFS[0]]
    + STAFF_ROLES
    + [SEPARATOR_DEFS[1]]
    + COLOR_DEFS
    + [SEPARATOR_DEFS[2]]
    + CLAN_ROLES
    + [SEPARATOR_DEFS[3]]
    + MEMBER_ROLES
)
ROLE_NAMES = {d["key"]: d["name"] for d in ALL_ROLE_DEFS}
COLOR_KEYS = [d["key"] for d in COLOR_DEFS]

STAFF_KEYS = ["ajudante", "mod", "admin", "pires"]
SEPARATOR_KEYS = {
    "staff": "sep_staff",
    "colors": "sep_colors",
    "clans": "sep_clans",
    "members": "sep_members",
}
SEPARATOR_ROLE_KEYS = tuple(SEPARATOR_KEYS.values())
APPROVER_KEYS = ["mod", "admin", "pires"]  # podem aprovar clans/parcerias

# (key do cargo, rótulo, emoji, grupo)
ROLE_BUTTONS = [
    ("homem", "Homem", "👨", "gender"),
    ("mulher", "Mulher", "👩", "gender"),
    ("heterossexual", "Heterossexual", "💙", "orientation"),
    ("homossexual", "Homossexual", "🌈", "orientation"),
    ("bissexual", "Bissexual", "💖", "orientation"),
    ("pansexual", "Pansexual", "💛", "orientation"),
    ("assexual", "Assexual", "🖤", "orientation"),
    ("notif_westbound", "Atualizações do Westbound", "🤠", "notif"),
    ("notif_servidor", "Atualizações do servidor", "🛠", "notif"),
    ("notif_avisos", "Avisos importantes", "📢", "notif"),
    ("adulto", "+18", "🔞", "adult"),
    ("lang_pt", "Português", "🇧🇷", "lang"),
    ("lang_en", "English", "🇺🇸", "lang"),
    ("lang_es", "Español", "🇪🇸", "lang"),
]
GENDER_KEYS = ("homem", "mulher")
LANG_KEYS = ("lang_pt", "lang_en", "lang_es")  # idioma: exclusivo (um por pessoa)
GROUP_ROW = {"gender": 0, "orientation": 1, "notif": 2, "adult": 3, "lang": 4}

# ── Categorias e canais ──────────────────────────────────────────────────────
# (nome-base, emoji, tipo de permissão, tópico, nome customizado opcional)
CATEGORIES = [
    {
        "name": "『 CENTRAL DE INFORMAÇÕES 』",
        "kind": "member_ro",
        "channels": [
            ("noticias", "📰", "member_ro", "Notícias da WEST CENTRAL."),
            ("avisos-central", "📢", "member_ro", "Avisos oficiais da WEST CENTRAL."),
            ("regras-west", "📜", "rules", "Regras da WEST CENTRAL. Leia antes de se verificar."),
            ("atualizações-west", "🤠", "member_ro", "Novidades e atualizações do Westbound."),
            ("atualizações-servidor", "🔧", "member_ro", "Mudanças e melhorias aqui no servidor."),
            ("novidades-central", "✨", "member_ro", "Novidades gerais da central."),
        ],
    },
    {
        "name": "『 ENTRADA E VERIFICAÇÃO 』",
        "kind": "member_ro",
        "channels": [
            ("verificar-se", "✅", "verify", "Clique no botão para se verificar e entrar na cidade."),
            ("escolher-cargos", "🎭", "member_ro", "Escolha seu gênero, orientação e notificações."),
            ("escolher-cor", "🎨", "member_ro", "Escolha a cor do seu nome."),
            ("boas-vindas", "👋", "member_ro", "Novos moradores da cidade."),
            (
                "clan-cargo", "🏰", "member_ro",
                "Escolha um clan aprovado para receber o cargo e atualizar seu apelido.",
                "🏰 | Clan cargo",
            ),
        ],
    },
    {
        "name": "『 COMUNIDADE WEST 』",
        "kind": "member_chat",
        "channels": [
            ("chat-west", "💬", "member_chat", "Bate-papo principal da comunidade."),
            ("conversa-geral", "🗣", "member_chat", "Assuntos gerais, fora do Westbound também."),
            ("mídia-west", "📸", "member_chat", "Prints, clipes e vídeos do Westbound."),
            ("midias-imagens", "📸", "member_chat", "Imagens e mídias da comunidade."),
            ("resenha", "💬", "member_chat", "Resenha da galera."),
            (
                "conversa-liberada", "🔞", "adult_chat",
                "Canal marcado como +18. O cargo +18 é obrigatório; mantenha o conteúdo dentro das regras do Discord.",
                "🔞 | Conversa liberada",
            ),
            ("dúvidas-west", "❓", "member_chat", "Dúvidas sobre o jogo e sobre o servidor."),
            ("sugestões-west", "💡", "member_chat", "Sugestões para o servidor e para a comunidade."),
            ("exposed", "🚨", "member_ro", "Exposed. Somente a staff (Ajudante ou acima) publica; só membros verificados veem."),
            ("comandos-bot", "🤖", "member_chat", "Use os comandos do bot aqui."),
        ],
    },
    {
        "name": "『 CLANS E PARCERIAS 』",
        "kind": "member_ro",
        "channels": [
            ("registrar-clan", "📝", "member_ro", "Registre o seu clan na WEST CENTRAL."),
            ("clans-anuncios", "📣", "member_ro", "Clans e parcerias aprovados."),
            ("lista-de-clans", "📋", "member_ro", "Lista de todos os clans registrados."),
            ("guerra-de-clãs", "⚔", "member_ro", "Anúncio de guerras entre clans. Líderes usam o botão do bot."),
            ("resultados-da-guerra", "🏆", "member_ro", "Resultados das guerras entre clans, publicados pelo bot."),
        ],
    },
    {
        "name": "『 TÉCNICAS WESTBOUND 』",
        "kind": "member_chat",
        "channels": [
            ("superpulo-cavalo", "🐎", "member_chat", "Como fazer o superpulo com o cavalo."),
            ("pulo-duplo-cavalo", "🏇", "member_chat", "Como fazer o pulo duplo com o cavalo."),
            ("pixel-embaixo-do-cavalo", "🎯", "member_chat", "Técnica do pixel embaixo do cavalo."),
            ("troca-rapida-armas-pc", "🔫", "member_chat", "Troca rápida de armas no PC."),
            ("otimização-mobile", "📱", "member_chat", "Dicas de otimização para mobile."),
            ("otimização-pc", "💻", "member_chat", "Dicas de otimização para PC."),
        ],
    },
    {
        "name": "『 ADMINISTRAÇÃO 』",
        "kind": "staff",
        "channels": [
            ("aprovacoes", "⚖", "staff", "Aprovação de clans e parcerias (Moderador ou acima)."),
            ("logs-admin", "🧾", "staff", "Registro das ações administrativas do bot."),
        ],
    },
]

RULES = [
    ("🤝 Respeito acima de tudo", "Trate todos com respeito. Ofensas, provocações e brigas não serão toleradas."),
    ("🚫 Zero preconceito", "Não toleramos racismo, machismo, homofobia, transfobia ou qualquer tipo de discriminação."),
    ("📵 Sem spam e flood", "Nada de mensagens repetidas, excesso de menções ou propaganda. O bot pune automaticamente."),
    ("🔗 Divulgação só pelos canais certos", "Convites de outros servidores só através do registro de clan ou do pedido de parceria."),
    ("🛡 Sem cheats e exploits", "Não divulgue scripts, executores ou qualquer coisa que viole os Termos do Roblox. Técnicas de gameplay são bem-vindas."),
    ("🔞 Conteúdo impróprio proibido", "Nada de conteúdo sexual, gore ou chocante. Respeite as regras do Discord e do Roblox."),
    ("🔒 Privacidade", "Não exponha dados pessoais de ninguém (doxxing) e não compartilhe prints de conversas privadas."),
    ("💬 Use os canais corretos", "Cada assunto no seu canal. Dúvidas em #dúvidas-west, sugestões em #sugestões-west."),
    ("⚖ A staff tem a palavra final", "Discordou de uma decisão? Fale com um Moderador ou Administrador com educação."),
    ("🔞 Idade mínima", "Siga os Termos do Discord: é preciso ter, no mínimo, 13 anos."),
]
