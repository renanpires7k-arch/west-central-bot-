"""Filtro de xingamentos.

1ª vez:  "pare de xingar! Aviso 1/2"
2ª vez:  "pare de xingar! Aviso 2/2" (último aviso)
3ª vez:  mute de 1 hora + o bot avisa no chat, marcando a pessoa, o que ela disse.

Staff (quem tem permissão de apagar mensagens: Ajudante, Moderador, Administrador, Pires) não é afetada.
A contagem de avisos fica salva (precisa do Volume do Railway para sobreviver a reinícios).

Para adicionar ou tirar palavras, edite as listas PALAVRAS_PT e PALAVRAS_EN logo abaixo.
"""
from __future__ import annotations

import logging
import re
import time
import unicodedata
from datetime import timedelta

import discord

from data import BEIGE, RED
from helpers import log_action, make_embed

log = logging.getLogger("west")

# ── Configurações ────────────────────────────────────────────────────────────
LIMITE = 3                  # na 3ª vez vem o mute (as duas primeiras são avisos)
DURACAO_MUTE = timedelta(hours=1)
APAGAR_MENSAGEM = True      # apaga a mensagem que tinha o xingamento
CENSURAR_NO_AVISO = False   # False = mostra a mensagem completa no aviso público; True = mostra só f**** , p**** ...
INTERVALO = 5               # segundos: várias mensagens seguidas não contam como vários avisos

# ── Palavras (sem acento e em minúsculas; variações com acento, repetição de letras e números são detectadas) ──
PALAVRAS_PT = """
puta putaria puteiro putinha fdp pqp vsf vtnc tnc vtmnc
porra caralho carai karalho crl krl cacete merda merdinha bosta
cu cuzao cuzinho buceta bct xoxota xereca ppk piroca punheta punheteiro siririca
foda foder fodase fodido fodida fudido fudida fodeu fode fodendo fuder
arrombado arrombada babaca idiota imbecil otario otaria trouxa cretino estupido estupida
vagabundo vagabunda vagaba vadia biscate desgracado desgracada
corno corna cornudo escroto escrota lazarento cagar cagou cagado
viado viadinho boiola baitola traveco sapatao retardado retardada mongoloide crioulo
"""
PALAVRAS_EN = """
fuck fucking fucker fucked motherfucker shit bitch asshole dick pussy cunt whore slut bastard
nigga nigger faggot
"""

# ── Detecção ─────────────────────────────────────────────────────────────────
LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})
SEPARADAS = re.compile(r"(?<![a-z])((?:[a-z][\s.\-_*]+){2,}[a-z])(?![a-z])")  # "f.d.p" / "p u t a"


def _sem_acento(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in texto if not unicodedata.combining(c)).lower()


def _colapsar(texto: str) -> str:
    return re.sub(r"([a-z])\1+", r"\1", texto)  # "puuuta" -> "puta"


def normalizar(texto: str) -> str:
    texto = re.sub(r"<[^>]+>|https?://\S+", " ", texto)  # tira menções, emojis do servidor e links
    texto = _sem_acento(texto).translate(LEET)
    texto = SEPARADAS.sub(lambda m: re.sub(r"[\s.\-_*]+", "", m.group(1)), texto)
    return _colapsar(texto)


_TERMOS = sorted({_colapsar(_sem_acento(p)) for p in (PALAVRAS_PT + " " + PALAVRAS_EN).split()}, key=len, reverse=True)
PADRAO = re.compile(r"(?<![a-z])(" + "|".join(re.escape(t) for t in _TERMOS) + r")(?![a-z])")


def encontrar(texto: str) -> list[str]:
    """Devolve as palavras feias achadas no texto (vazio se está limpo)."""
    return PADRAO.findall(normalizar(texto))


def _mascarar(palavra: str) -> str:
    return palavra[0] + "*" * (len(palavra) - 1)


# ── Gerenciamento de avisos ──────────────────────────────────────────────────
def consultar_avisos(bot, guild_id: int, user_id: int) -> int:
    """Retorna a quantidade atual de avisos de xingamento registrados para o usuário."""
    dados = bot.store.guild(guild_id).get("xingamentos", {})
    return max(0, int(dados.get(str(user_id), 0)))


async def remover_aviso(
    bot,
    guild: discord.Guild,
    user_id: int,
    quantidade: int = 1,
    remover_mute: bool = False,
) -> tuple[int, bool]:
    """Remove aviso(s) de xingamento de user_id e opcionalmente tira o timeout.

    `quantidade=0` zera todos os avisos do membro.
    Retorna `(avisos_removidos, mute_removido)`.
    """
    dados = bot.store.guild(guild.id).setdefault("xingamentos", {})
    chave = str(user_id)
    atual = max(0, int(dados.get(chave, 0)))

    if quantidade <= 0 or quantidade >= atual:
        removidos = atual
        dados.pop(chave, None)
    else:
        removidos = quantidade
        dados[chave] = atual - quantidade

    if removidos > 0 or chave in dados:
        bot.store.save()

    mute_removido = False
    if remover_mute:
        membro = guild.get_member(user_id)
        if membro and membro.timed_out_until:
            try:
                await membro.timeout(None, reason="Remoção de punição por xingamento")
                mute_removido = True
            except discord.HTTPException:
                log.warning("Não consegui remover o timeout de %s", membro)

    return removidos, mute_removido


# ── Ação ─────────────────────────────────────────────────────────────────────
ULTIMO: dict[tuple[int, int], float] = {}


async def _apagar(message: discord.Message) -> None:
    if not APAGAR_MENSAGEM:
        return
    try:
        await message.delete()
    except discord.HTTPException:
        pass


async def tratar(bot, message: discord.Message, achados: list[str]) -> None:
    guild, member, canal = message.guild, message.author, message.channel
    chave = (guild.id, member.id)
    agora = time.monotonic()
    if agora - ULTIMO.get(chave, -999.0) < INTERVALO:
        await _apagar(message)  # rajada de mensagens: só apaga, não conta outro aviso
        return
    ULTIMO[chave] = agora

    # contagem (sem await entre ler e gravar, assim nunca conta duas vezes)
    dados = bot.store.guild(guild.id).setdefault("xingamentos", {})
    n = int(dados.get(str(member.id), 0)) + 1
    if n < LIMITE:
        dados[str(member.id)] = n
    else:
        dados.pop(str(member.id), None)  # depois do mute, recomeça do zero
    bot.store.save()

    await _apagar(message)
    mencao = discord.AllowedMentions(users=[member])

    if n < LIMITE:
        extra = f" O próximo é **mute de {int(DURACAO_MUTE.total_seconds() // 3600)} hora**." if n == LIMITE - 1 else ""
        try:
            await canal.send(f"⚠️ {member.mention}, pare de xingar! **Aviso {n}/{LIMITE - 1}**{extra}",
                             delete_after=30, allowed_mentions=mencao)
        except discord.HTTPException:
            pass
        await log_action(bot, guild, f"⚠️ Xingamento • aviso {n}/{LIMITE - 1}",
                         f"{member.mention} em {canal.mention}: `{', '.join(sorted(set(achados)))}`", color=BEIGE)
        return

    # 3ª vez: mute + aviso público
    silenciado = True
    try:
        await member.timeout(DURACAO_MUTE, reason="Xingamentos repetidos")
    except discord.HTTPException:
        silenciado = False
        log.warning("Não consegui silenciar %s (cargo acima do bot ou sem permissão)", member)

    if CENSURAR_NO_AVISO:
        disse = ", ".join(_mascarar(p) for p in sorted(set(achados)))
    else:
        disse = discord.utils.escape_mentions(discord.utils.escape_markdown(message.content))[:900] or "—"
    horas = int(DURACAO_MUTE.total_seconds() // 3600)
    embed = make_embed(
        f"🔇 MUTE DE {horas} HORA" if silenciado else "🚫 XINGAMENTO REPETIDO",
        f"{member.mention} ignorou os avisos e xingou de novo."
        + (f" Foi **silenciado(a) por {horas} hora**." if silenciado else " (Não consegui silenciar: ele(a) tem um cargo acima do meu.)"),
        color=RED, footer="WEST CENTRAL • Moderação",
        fields=[("💬 O que ele(a) disse", f"> {disse}", False), ("📊 Avisos", f"{LIMITE - 1}/{LIMITE - 1} ignorados", True)],
    )
    try:
        await canal.send(content=member.mention, embed=embed, allowed_mentions=mencao)
    except discord.HTTPException:
        pass
    await log_action(bot, guild, "🔇 Mute por xingamento",
                     f"{member.mention} em {canal.mention} • {'silenciado por ' + str(horas) + 'h' if silenciado else 'FALHA ao silenciar'}\n"
                     f"Palavras: `{', '.join(sorted(set(achados)))}`", color=RED)


def instalar(bot) -> None:
    """Chame em setup_hook: liga o filtro (funciona junto com o anti-spam, sem conflito)."""

    async def filtro(message: discord.Message) -> None:
        if message.author.bot or message.guild is None or not message.content:
            return
        if hasattr(bot, "is_target") and not bot.is_target(message.guild):
            return
        canal_liberado = bot.store.guild(message.guild.id)["channels"].get("conversa-liberada")
        if canal_liberado and (
            message.channel.id == canal_liberado
            or getattr(message.channel, "parent_id", None) == canal_liberado
        ):
            return
        member = message.author
        if not isinstance(member, discord.Member):
            return
        perms = member.guild_permissions
        if perms.administrator or perms.manage_messages:
            return  # staff é isenta
        achados = encontrar(message.content)
        if not achados:
            return
        try:
            await tratar(bot, message, achados)
        except Exception:
            log.exception("Erro no filtro de xingamentos")

    bot.add_listener(filtro, "on_message")
    log.info("Filtro de xingamentos: módulo ativo (%s palavras)", len(_TERMOS))
