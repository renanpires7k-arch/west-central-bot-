async def finish_verification(interaction: discord.Interaction, nome: str, sigla: Optional[str]) -> None:
    """Última etapa: cargo Membro, apelido (SIGLA | Nome), boas-vindas e registro."""
    bot, guild, member = interaction.client, interaction.guild, interaction.user
    if not interaction.response.is_done():
        await interaction.response.defer(ephemeral=True)

    async def done(embed: discord.Embed) -> None:
        await interaction.followup.send(embed=embed, ephemeral=True)

    membro = get_role(bot, guild, "membro")
    if membro is None:
        return await done(error_embed("O cargo **Membro** não foi encontrado. Avise a administração."))
    if membro in member.roles:
        return await done(make_embed("✅ Você já está verificado!", "Aproveite a cidade, parceiro. 🤠", color=GREEN))
    try:
        await member.add_roles(membro, reason="Verificação — WEST CENTRAL")
    except discord.Forbidden:
        return await done(error_embed(
            "Não consegui te dar o cargo **Membro**. Avise a administração: o cargo do bot precisa estar acima de **Membro**."))

    ok, nick = await set_nick(member, sigla, nome)
    cargos = get_channel(bot, guild, "escolher-cargos")
    cores = get_channel(bot, guild, "escolher-cor")
    linhas = ["Bem-vindo à **WEST CENTRAL**! Todos os canais foram liberados."]
    linhas.append(f"🏷 Seu apelido: **{nick}**" if ok else
                  f"⚠️ Não consegui mudar seu apelido (o Discord não permite para o dono ou cargos acima do bot). Pedimos que você mude manualmente para **{nick}**.")
    if cargos and cores:
        linhas.append(f"\nAgora escolha seus cargos em {cargos.mention} e a cor do nome em {cores.mention}.")
    await done(make_embed("✅ Verificação concluída!", "\n".join(linhas), color=GREEN))
    await post_welcome(bot, member, sigla)
    await log_action(
        bot, guild, "✅ Membro verificado",
        f"{member.mention} (`{member}`) se verificou como **{nick}**" + (f" • clan **{sigla}**" if sigla else " • sem clan") + ".",
        color=GREEN)
```[cite: 1, 7]

### Como aplicar e verificar
<Steps>
  <Step subtitle="2 min" title="Atualize o views.py e reinicie o bot">
    Salve a alteração em `views.py` e reinicie o processo do bot no seu servidor ou hospedagem[cite: 1, 4].
    *Verification:* Os logs do bot mostram que ele reconectou sem erros de sintaxe ou importação[cite: 4].
  </Step>
  <Step subtitle="2 min" title="Garanta o painel original no canal de verificação">
    Se a mensagem `✅ Verificação concluída!` ficou no lugar do painel dentro do canal `#verificar-se`, apague essa mensagem antiga e rode `/west setup atualizar_mensagens: True`[cite: 3, 4, 7].
    *Verification:* O canal `#verificar-se` exibe o painel `🔐 PORTÃO DA CIDADE • VERIFICAÇÃO` com o botão verde **VERIFICAR-SE** abaixo[cite: 1, 3].
  </Step>
  <Step subtitle="2 min" title="Teste a verificação com uma conta sem cargo Membro">
    Clique em **VERIFICAR-SE**, preencha o nome e a sigla do clan e envie o formulário[cite: 1].
    *Verification:* O painel com o botão **VERIFICAR-SE** permanece intacto no canal para outros membros, o apelido muda para `SIGLA | Nome`, e o aviso `✅ Verificação concluída!` aparece apenas na resposta privada da interação[cite: 1, 3, 7].
  </Step>
</Steps>

Se o painel no canal continuar sumindo ou sendo editado após o envio do modal, mande um print mostrando a mensagem logo acima ou abaixo do embed no canal `#verificar-se` para vermos qual mensagem o bot está editando.
