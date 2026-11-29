# vagas-telegram-filter

Filtro de vagas para grupos do Telegram. O programa lê as postagens de um grupo de vagas (texto **e imagens**), usa a IA do Google Gemini para separar só as vagas que interessam a você e envia essas vagas, com a imagem original, para o seu chat e/ou para um grupo seu.

Vem configurado para **vagas de tecnologia** (TI, dados, infraestrutura, redes, suporte, programação, automação, telecom), mas o critério é um arquivo de texto: troque por saúde, administrativo, estágio ou qualquer outro nicho sem mexer no código.

## O que ele faz

```
Grupo de vagas (origem)                                         Seu chat / seu grupo
        │                                                                ▲
        ▼                                                                │
 lê as postagens ──► agrupa álbuns ──► Gemini classifica cada vaga ──► bot envia só as relevantes
 (Telethon)          (várias imagens)   (critério em criterio.txt)      (imagem + dados + link)
```

- **Varredura retroativa** (`retroativo.py`): lê o grupo de um período (dia, semana, mês ou N dias), classifica e envia. Roda e termina.
- **Listener contínuo** (`listener.py`): fica ligado e processa cada nova postagem na hora.
- **Imagens**: vagas postadas só como imagem (cartaz, print) também são lidas. Álbuns com várias vagas de áreas diferentes são separados vaga a vaga, e é enviada a imagem da vaga certa.
- **Relevância em dois níveis**: `direta` (vaga do seu nicho) e `adjacente` (de outra área, mas com componente relevante). As duas são enviadas, com rótulos diferentes.
- **Sem duplicatas**: histórico das vagas já enviadas, compartilhado entre os dois modos.
- **Respeita limites**: controla requisições por minuto, trata erro 429 e para quando a cota diária da API acaba, guardando o progresso em cache para continuar depois.
- **Resumo diário** (listener): uma mensagem por dia com quantas vagas chegaram e quantas eram do seu nicho. Avisos técnicos vão só para o seu chat pessoal.
- **Monitoramento opcional**: ping periódico para um serviço externo (como Healthchecks.io) que avisa se o programa parar.

## Requisitos

- Python 3.10 ou superior
- Uma conta do Telegram que participe do grupo de origem
- Um bot do Telegram (criado no @BotFather)
- Uma chave da API do Gemini (a camada gratuita costuma ser suficiente para um grupo de volume moderado; confira os limites atuais na sua conta)

## Instalação

```bash
git clone https://github.com/SEU_USUARIO/vagas-telegram-filter.git
cd vagas-telegram-filter
python -m venv .venv
# Windows: .venv\Scripts\activate    |    Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env     # Windows: copy .env.example .env
```

## Configuração

### 1. Credenciais

| O quê | Onde conseguir | Variável |
|---|---|---|
| API ID e API Hash do Telegram | <https://my.telegram.org> → *API development tools* | `TG_API_ID`, `TG_API_HASH` |
| Token do bot | No Telegram, converse com **@BotFather** → `/newbot` | `BOT_TOKEN` |
| ID do seu chat pessoal | Mande `/start` para o seu bot e depois use o **@userinfobot** (ou abra `https://api.telegram.org/bot<TOKEN>/getUpdates`) | `MEU_CHAT_ID` |
| Chave do Gemini | <https://aistudio.google.com/apikey> | `GEMINI_API_KEY` |

> O bot só consegue escrever para você depois que você enviar `/start` para ele.

### 2. IDs dos grupos

Rode uma vez (na primeira execução o Telegram pede o seu telefone e um código de login):

```bash
python listar_grupos.py
```

Copie o ID do grupo de **origem** (de onde as vagas vêm) para `TG_GRUPO_VAGAS`.

### 3. Grupo de destino (opcional)

Se quiser que o bot publique as vagas num grupo para outras pessoas:

1. Crie o grupo e adicione o seu bot como **administrador**.
2. Em *Permissões*, desligue "Enviar mensagens" para os membros: assim só o bot publica.
3. Rode `python listar_grupos.py` de novo, pegue o ID do grupo novo e coloque em `GRUPO_DESTINO_ID`.

### 4. Modelo do Gemini

O padrão é `gemini-3.5-flash-lite`, mas **nomes de modelos e limites mudam com o tempo**. Se aparecer erro 404 ("model not found"), consulte os modelos disponíveis para a sua chave no Google AI Studio e ajuste `GEMINI_MODEL` no `.env`.

### Tabela completa de variáveis

| Variável | Obrigatória | Descrição |
|---|---|---|
| `TG_API_ID`, `TG_API_HASH` | sim | Credenciais da API do Telegram |
| `TG_GRUPO_VAGAS` | sim | ID do grupo de origem |
| `BOT_TOKEN` | sim | Token do bot |
| `MEU_CHAT_ID` | sim | Seu chat pessoal (recebe cópia das vagas e os avisos) |
| `GEMINI_API_KEY` | sim | Chave do Gemini |
| `GRUPO_DESTINO_ID` | não | Grupo/canal onde o bot também publica |
| `GEMINI_MODEL` | não | Modelo do Gemini (padrão `gemini-3.5-flash-lite`) |
| `CRITERIO_ARQUIVO` | não | Caminho do arquivo de critério (padrão `criterio.txt`) |
| `ROTULO_DIRETA`, `ROTULO_ADJACENTE` | não | Título das mensagens (ex.: `💻 Vaga de Tecnologia`) |
| `NOME_AREA` | não | Usado no resumo: "sendo X na `<NOME_AREA>`" (ex.: `área de TI`) |
| `RODAPE` | não | Texto no fim de cada vaga (bom para creditar a fonte) |
| `RESUMO_HORA` | não | Hora do resumo diário no listener (padrão `08:00`) |
| `RESUMO_NO_GRUPO` | não | `1` envia o resumo também ao grupo; `0` só para você |
| `HEARTBEAT_URL`, `HEARTBEAT_MIN` | não | Monitor externo e intervalo do ping (min) |
| `RPM` | não | Máximo de chamadas por minuto no listener (padrão 12) |
| `DATA_DIR` | não | Pasta de sessão, histórico e cache (padrão: pasta atual) |
| `SESSION_NAME` | não | Nome do arquivo de sessão do Telegram |

## Escolhendo o que é "vaga relevante"

Tudo é decidido pelo arquivo **`criterio.txt`**, escrito em linguagem natural. Ele define o que é `direta`, `adjacente` e `nenhuma`. O padrão é tecnologia. Para outro nicho, copie um exemplo da pasta `exemplos/`:

```bash
cp exemplos/criterio_saude.txt criterio.txt
```

Exemplos incluídos: `criterio_saude.txt`, `criterio_administrativo_financeiro.txt` e `criterio_estagio_aprendiz.txt`. Ajuste também `ROTULO_DIRETA`, `ROTULO_ADJACENTE` e `NOME_AREA` no `.env`.

Dicas para escrever um bom critério: liste cargos e palavras-chave típicas, diga o que **não** considerar, e peça para ser "generoso" ou "rigoroso" na fronteira. Ao editar o critério, o cache de classificações é descartado automaticamente.

## Uso

### Varredura retroativa

```bash
python retroativo.py --periodo dia      # hoje desde 00:00
python retroativo.py --periodo semana   # últimos 7 dias
python retroativo.py --periodo mes      # últimos 30 dias
python retroativo.py --dias 3           # últimos N dias
```

Opções úteis:

| Opção | Efeito |
|---|---|
| `--dry-run` | classifica e mostra o resultado, **sem enviar nada** (comece por aqui) |
| `--destino eu\|grupo\|ambos` | para onde enviar (padrão `ambos`) |
| `--rpm N` | máximo de chamadas por minuto (ajuste ao limite da sua conta) |
| `--paralelo N` | chamadas simultâneas ao Gemini (padrão 3) |
| `--ignorar-historico` | reenvia vagas já enviadas |
| `--sem-cache` | reclassifica tudo, ignorando o cache |

Se a cota diária do Gemini acabar no meio, o programa avisa e guarda o que já classificou; rode de novo depois que a cota reiniciar e ele continua de onde parou.

### Listener contínuo

```bash
python listener.py
```

Mantém o programa ligado e processa cada nova postagem. Se ele ficar fora do ar por um tempo, rode `retroativo.py --periodo dia` para recuperar o que passou; o histórico evita duplicatas.

> **Não rode o listener e o retroativo ao mesmo tempo** com o mesmo arquivo de sessão: o Telethon usa SQLite e vai acusar `database is locked`.

## Deixando rodando 24 horas

O listener precisa de um computador ligado. Opções:

- **Seu próprio computador.** No Windows, use o *Agendador de Tarefas* com o gatilho "Ao fazer logon" executando `python listener.py`.
- **Um servidor Linux (VPS, Raspberry Pi, nuvem).** Crie um serviço `systemd`:

```ini
[Unit]
Description=Listener de vagas
After=network-online.target

[Service]
User=SEU_USUARIO
WorkingDirectory=/caminho/vagas-telegram-filter
ExecStart=/caminho/vagas-telegram-filter/.venv/bin/python listener.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable --now vagas
journalctl -u vagas -f      # acompanhar o log
```

Algumas observações:

- Faça o login do Telegram **no próprio servidor** (rode o programa uma vez e digite o código). Não copie o arquivo `.session` entre máquinas em uso simultâneo.
- Não deixe a pasta do projeto em serviços de sincronização (OneDrive, Dropbox): o arquivo de sessão é um banco SQLite e pode corromper.
- Ofertas gratuitas de nuvem mudam de regras e podem desligar máquinas ociosas. Leia as condições do provedor e mantenha cópia da sessão e do histórico. Use `HEARTBEAT_URL` para ser avisado se o programa parar.

## Limites e custos

- A API do Gemini tem limites por minuto e por dia que dependem do modelo e da sua conta. Eles aparecem no painel do Google AI Studio. Ajuste `--rpm` / `RPM` para ficar abaixo do limite por minuto.
- O programa já economiza chamadas: descarta mensagens curtas, ignora postagens repetidas, usa o cache e para quando a cota diária acaba.
- Como o modelo recebe várias imagens por postagem, álbuns grandes custam mais tokens.

## Privacidade, segurança e uso responsável

- **Nunca publique o `.env` nem os arquivos `*.session`.** A sessão dá acesso à sua conta do Telegram. O `.gitignore` já os exclui, mas confira antes de cada `git push`. Se algo vazar, revogue a sessão em *Telegram → Configurações → Dispositivos* e troque o token do bot no @BotFather e a chave do Gemini.
- **O conteúdo das postagens (texto e imagens) é enviado à API do Google** para ser classificado. Verifique os termos do plano que você usa.
- **Peça autorização ao administrador do grupo de origem** antes de republicar as vagas em outro lugar. Credite a fonte (use `RODAPE`; o link da mensagem original já é incluído) e leve público de volta ao grupo dele, em vez de substituí-lo.
- Vagas costumam ter telefone, e-mail e nomes. Não republique dados pessoais de candidatos nem conversas.
- Respeite os termos de uso do Telegram e as regras do grupo. Automatizar uma conta de usuário tem riscos: use com moderação e não faça spam.
- Este projeto não é afiliado ao Telegram nem ao Google, e é fornecido sem garantias (veja a licença).

## Solução de problemas

| Sintoma | Causa provável e solução |
|---|---|
| `Variável X ausente` | Falta preencher o `.env` (copie o `.env.example`). |
| Erro 404 / `NOT_FOUND` do Gemini | Modelo indisponível para a sua chave. Troque `GEMINI_MODEL`. |
| Erro 429 / `RESOURCE_EXHAUSTED` | Limite por minuto: reduza `--rpm` e `--paralelo`. Se mencionar limite por dia, espere a cota reiniciar. |
| `database is locked` | Há outro processo usando o mesmo arquivo de sessão. Feche o listener antes de rodar o retroativo (ou vice-versa). |
| O bot não envia para o grupo | O bot precisa ser **administrador** do grupo, e o ID costuma começar com `-100`. Confira com `listar_grupos.py`. |
| O bot não envia para você | Envie `/start` para o bot e confira o `MEU_CHAT_ID`. |
| Nenhuma vaga encontrada | Rode com `--dry-run` e veja a coluna `relevancia` no log. Talvez o critério esteja rígido: edite o `criterio.txt`. |
| Pede login do Telegram toda vez | O arquivo de sessão não está sendo salvo/lido: confira `DATA_DIR` e `SESSION_NAME`. |

## Estrutura

```
core.py              configuração, classificação com o Gemini, histórico, cache e envio
retroativo.py        varredura de um período
listener.py          processamento contínuo, resumo diário e monitoramento
listar_grupos.py     lista seus grupos com os IDs
criterio.txt         critério de seleção (padrão: tecnologia)
exemplos/            critérios prontos para outros nichos
.env.example         modelo de configuração
```

Arquivos gerados em execução (ignorados pelo Git): `vagas_enviadas.json`, `cache_classificacao.json`, `estatisticas_diarias.json` e `*.session`.

## Contribuindo

Contribuições são bem-vindas: novos exemplos de critério, melhorias de documentação, correções e ideias. Abra uma *issue* descrevendo o problema ou a sugestão, ou envie um *pull request*. Ao enviar logs, **apague tokens, chaves e IDs privados**.

## Licença

[MIT](LICENSE).
