# 🤠 WEST CENTRAL — Bot do Discord (Westbound)

Bot que **cria e configura sozinho** o servidor inteiro: categorias, canais, cargos (inclusive as 30 cores), permissões e todas as mensagens com botões (verificação, cargos, cores, registro de clans e parcerias).

Tudo é **idempotente**: se o bot reiniciar, ele não duplica nada — só cria o que estiver faltando.

---

## 1) Criar o bot no Discord (você faz, leva 3 minutos)

1. Acesse https://discord.com/developers/applications → **New Application** → nome: `West Central`.
2. Aba **Bot** → **Reset Token** → copie o token (guarde em segredo, **nunca** coloque no GitHub).
3. Ainda na aba **Bot**, role até **Privileged Gateway Intents** e ative as duas:
   - ✅ **Server Members Intent**
   - ✅ **Message Content Intent**
4. Aba **General Information** → copie o **Application ID**.
5. Abra este link (troque `SEU_APPLICATION_ID`) para adicionar o bot ao servidor:

```
https://discord.com/oauth2/authorize?client_id=SEU_APPLICATION_ID&permissions=8&scope=bot%20applications.commands
```

   A permissão **Administrador** (`permissions=8`) é necessária: o bot cria cargos e canais com permissões personalizadas.

6. No servidor: **Configurações → Cargos** e arraste o cargo do bot para o **topo** da lista.
7. Ative o **Modo Desenvolvedor** (Configurações → Avançado), clique com o botão direito no ícone do servidor → **Copiar ID do servidor** (será o `GUILD_ID`).

## 2) Subir para o GitHub

Crie um repositório **privado** e envie estes arquivos (o `.gitignore` já protege o `.env`):

```bash
git init
git add .
git commit -m "WEST CENTRAL bot"
git branch -M main
git remote add origin https://github.com/SEU_USUARIO/west-central-bot.git
git push -u origin main
```

## 3) Hospedar no Railway

1. https://railway.com → **New Project** → **Deploy from GitHub repo** → escolha o repositório.
2. Aba **Variables**, adicione:
   | Variável | Valor |
   |---|---|
   | `DISCORD_TOKEN` | o token do bot |
   | `GUILD_ID` | o ID do seu servidor |
3. **Volume (recomendado):** clique com o botão direito no projeto → **Volume** → monte em `/data`. O Railway define `RAILWAY_VOLUME_MOUNT_PATH` sozinho e o bot guarda as configurações lá. Sem volume ele continua funcionando (reencontra cargos, canais e mensagens pelo nome), mas é mais seguro com volume.
4. Aguarde o deploy. Nos **Logs** deve aparecer `Conectado como ...`. Em seguida o bot monta o servidor sozinho (leva 1 a 2 minutos por causa dos 49 cargos).

> ⚠️ Plano gratuito do Railway: os serviços podem "dormir" quando ficam ociosos e o crédito acaba. Para o bot ficar online 24h, use o plano Hobby ($5/mês).

## 4) O que o bot faz sozinho

| Sistema | Como funciona |
|---|---|
| **Estrutura** | 6 categorias, 27 canais e separadores visuais, com permissões e hierarquia de cargos |
| **Verificação** | Novato só vê `regras-west` e `verificar-se`. O botão **VERIFICAR-SE** dá o cargo **Membro**, libera os canais, o canal de verificação some e a boas-vindas é enviada |
| **Cargos** | Botões de gênero (exclusivo), orientação e notificações. Clicou = adiciona, clicou de novo = remove |
| **Separadores de cargos** | O bot organiza a lista em Staff, Clans, Cores e Membros, mantendo o separador de cada pessoa conforme seus cargos |
| **Cores** | 30 cargos de cor (nomes discretos `◦ Vermelho`…). Dois menus + botão de remover. Só **uma** cor por vez |
| **Clans** | Botão → formulário em 2 etapas → aprovação → anúncio em `clans-anuncios`; o líder registrado pode editar os dados pelo botão no anúncio, e a mudança da sigla atualiza cargos e apelidos |
| **Parcerias** | Mesmo fluxo, com cargo **Parceiro** |
| **Cargos de clan** | No canal `🏰 | Clan cargo`, membros verificados escolhem um clan aprovado, recebem o cargo `Clan • SIGLA` e têm o apelido atualizado |
| **Anti-spam** | Flood (6 msgs/6s), mensagens repetidas, 5+ menções e convites de outros servidores → apaga e silencia 10 min. Staff é ignorada |
| **Logs** | Entradas, saídas, expulsões, banimentos, verificações, aprovações, anti-spam, cargos/canais apagados → `logs-admin` |
| **Booster** | Quem dá boost no servidor recebe o cargo **Booster** automaticamente |
| **Ranking de convites** | O painel mostra o top 5 por entradas atribuídas a convites; o histórico fica salvo no volume de dados |
| **Prêmio de convites** | Hoje, 15/12/2026 às 15h de Brasília, o bot oferece por DM o cargo **Ajudante** ao maior convidador (exceto o dono). Cada pessoa tem 15 minutos para aceitar ou recusar; se estiver fora do servidor, recebe um convite e ganha o cargo ao voltar |

### Comandos (opcionais)
- `/painel` — abre um painel privado com as ferramentas administrativas: reset de verificação, remoção de clans por seleção (também limpa anúncios e cargos específicos), setup/status, anúncios, notícias e mensagens do bot.
- `/convite` — gera seu link pessoal de convite; continua disponível para todos.
- O painel administrativo segue a restrição atual do bot: somente `OWNER_ID` pode abri-lo.
- Na primeira inicialização após esta atualização, o bot remove os avisos antigos de xingamento e tenta desmutar todos os membros que estiverem com timeout ativo no servidor configurado.

## 5) Detalhes que você deve saber

- Além dos canais pedidos, o bot cria a categoria **ADMINISTRAÇÃO** com `aprovacoes` e `logs-admin` (só a staff vê). Eles são necessários para a aprovação de clans e o registro de ações.
- **Pires** e **Administrador**: Pires tem permissão de administrador; Administrador tem permissões amplas de gestão, sem ser admin total.
- **Cor do nome:** os 4 cargos de staff (Pires, Administrador, Moderador, Ajudante) têm cor própria e ficam *acima* dos cargos de cor, então a staff vê a cor do cargo em vez da cor escolhida. Isso é proposital: moderador só consegue punir quem está abaixo dele na hierarquia. Se quiser que a staff use a cor escolhida, deixe esses cargos sem cor em **Configurações → Cargos**.
- Os botões de clan/parceria só funcionam para quem já é **Membro**.
- Para testar no seu PC: `pip install -r requirements.txt`, copie `.env.example` para `.env`, preencha e rode `python main.py`.

## 6) Problemas comuns

| Sintoma | Solução |
|---|---|
| `PrivilegedIntentsRequired` nos logs | Ative as duas intents no Developer Portal (passo 1.3) |
| Cargos criados fora de ordem / "sem permissão" | Suba o cargo do bot para o topo e use **Painel → Servidor → Executar setup** |
| Botão não responde logo após reiniciar | Aguarde alguns segundos, o bot ainda está conectando |
| Formulário de clan não chega ao solicitante | O membro precisa permitir mensagens privadas do servidor |

## 7) Idiomas (Português • English • Español)

O servidor tem **3 idiomas**. Cada pessoa escolhe o seu e só vê os canais daquele idioma.

**Como funciona**
- No `verificar-se` há **3 botões** (🇧🇷 VERIFICAR-SE • 🇺🇸 VERIFY • 🇪🇸 VERIFICARSE). O botão escolhido define o idioma: o formulário, as mensagens e a boas-vindas saem nesse idioma, e a pessoa recebe **Membro** + o cargo do idioma (**Português**, **English** ou **Español**).
- Quem já é membro troca de idioma nos botões do canal `escolher-cargos`.
- Os canais em inglês e espanhol são **cópias** dos originais, com nomes traduzidos e sufixo `-en` / `-es`. Os painéis (cargos, cores, clans…) são publicados traduzidos nas cópias.
- **Reenvio traduzido (texto + imagens)** só nos canais de **avisos** (notícias, avisos, atualizações, novidades, exposed, anúncios de clans, guerra e resultados). Nos canais de **conversa** (chat, mídia, resenha, dúvidas, sugestões, técnicas…) cada idioma conversa normalmente na sua própria cópia, sem reenvio.
- `verificar-se` é único para os 3 idiomas e o canal **Conversa liberada (+18)** não ganha cópias.

**Primeira vez (comandos, só o dono)**
1. Faça o deploy e espere o bot criar os 3 cargos de idioma e republicar os painéis.
2. `/idiomas criar` — cria as cópias em inglês e espanhol (use `copiar_antigas` para copiar avisos recentes).
3. `/idiomas migrar confirmar:CONFIRMAR` — os canais originais passam a ser liberados pelo cargo **Português** e todos os membros atuais recebem esse cargo.

Outros comandos: `/idiomas canal` (liga/desliga o reenvio de um canal de avisos), `/idiomas listar`, `/idiomas desfazer`.

A lista padrão dos canais com reenvio está em `FORWARD_SLUGS`, no topo de `espelho.py`. A tradução usa o Google Tradutor via `deep-translator` (sem chave de API).
