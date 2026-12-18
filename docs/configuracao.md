# Configuração detalhada

## Campos do `config.env`

| Campo | Para que serve |
|---|---|
| `NOME_EMPRESA`, `NOME_USUARIO` | Aparecem no prompt e na mensagem de resumo. |
| `FUSO_HORARIO` | Fuso das janelas de 7 dias e do horário no painel. |
| `USAR_GOOGLE`, `USAR_META` | `sim` ou `nao`. Desligue o canal que você não usa. |
| `FONTE_CLIENTES` | `google_sheets`, `csv` ou `clickup`. |
| `GRUPO_ROTULO` | Como chamar os grupos no painel e na mensagem: Squad, Time, Gestor, Carteira... |
| `PALAVRAS_IGNORAR_NOME` | Palavras tiradas dos nomes antes de comparar cliente com conta. Ex.: `ltda, loja`. |
| `PLANILHA_ID`, `PLANILHA_ABA` | Planilha de clientes (modo `google_sheets`) ou de IDs (opcional no modo `clickup`). |
| `CLICKUP_*` | Só no modo `clickup`. Veja abaixo. |
| `PAINEL_ARTIFACT_SLUG`, `PAINEL_URL` | Artefato do painel. Vazio = só a mensagem. |

## Planilha de clientes

Colunas (a primeira linha é o cabeçalho, a ordem não importa):

| Coluna | Obrigatória | Conteúdo |
|---|---|---|
| `cliente` | sim | Nome do cliente. |
| `grupo` | não | Squad/time/gestor. Vazio = "Sem grupo". |
| `google_ads_ids` | não | ID(s) da conta Google Ads, com ou sem traços. Vários: separe por `;`. |
| `meta_ads_ids` | não | ID(s) da conta de anúncios do Meta, com ou sem `act_`. Vários: separe por `;`. |
| `ativo` | não | `não` tira da revisão. Vazio = ativo. |
| `contrata_google` | não | `sim`/`não`. Destaca quem contrata Google mas não está rodando. |

### Onde achar os IDs

- **Google Ads**: no canto superior do Google Ads, o número `123-456-7890` da conta. Na MCC, aparece na lista de contas.
- **Meta Ads**: no Gerenciador de Anúncios, menu de contas ou URL (`act=111111111111111`). Também em Configurações do negócio → Contas de anúncios.
- **ID da planilha**: na URL, entre `/d/` e `/edit`.

Também dá para pedir ao Claude, com o Composio ligado:
> Liste as contas do Google Ads e do Meta Ads que eu tenho acesso, com nome e ID, numa tabela.

E depois:
> Monte a planilha de clientes no formato do modelo clientes.exemplo.csv cruzando esta lista de clientes com essas contas.

## Modo ClickUp

A lista indicada em `CLICKUP_LISTA_ID` deve ter **uma tarefa por cliente**, com o nome da tarefa = nome do cliente.

- `CLICKUP_STATUS_ATIVOS`: status que contam como ativo, entre aspas e separados por vírgula. Ex.: `"\"ativo\", \"onboarding\""`.
- `CLICKUP_CAMPO_GRUPO_ID` (opcional): campo dropdown que diz o grupo do cliente. Cada opção vira um grupo.
- `CLICKUP_CAMPO_PRODUTOS_ID` + `CLICKUP_ROTULO_GOOGLE_ID` (opcionais): campo de rótulos com os produtos contratados e o UUID do rótulo de Google Ads.
- `PLANILHA_ID` (opcional): se preenchida, a planilha é usada só para pegar os IDs das contas de cada cliente do ClickUp (cruzando pelo nome). Sem ela, as contas são encontradas pelo nome.

Para achar os IDs, peça ao Claude com o conector do ClickUp ligado:
> Me dê o ID da lista "Clientes" e os IDs e opções dos campos personalizados dela.

## Conexões no Composio

- **Google Ads**: conecte cada conta gerenciadora (MCC) que tem os clientes. O agente descobre sozinho as conexões ativas a cada execução e lista as contas de cada uma.
- **Meta Ads**: conecte um usuário com acesso de leitura às contas de anúncio. Contas sem acesso aparecem em "Meta: conta sem permissão de leitura no conector".

## Problemas comuns

| O que aparece | O que fazer |
|---|---|
| "Google: conta não encontrada pelo nome" | Informe o ID na planilha, ou ajuste `PALAVRAS_IGNORAR_NOME`. Se o cliente não roda Google, ignore. |
| "Google: ID informado sem acesso no conector" | O ID está errado ou a conta não está em nenhuma MCC conectada no Composio. |
| "Meta: conta sem permissão de leitura" | Dê acesso à conta para o usuário conectado no Composio. |
| "o agente Meta falhou" | Reconecte o Meta Ads no Composio (o token expira). |
| Cliente com nome parecido pegou a conta errada | Informe o ID na planilha: IDs sempre têm prioridade sobre o nome. |
| Execução estourou o tempo | Normal com muitas contas: o agente Google busca em partes e continua de onde parou. |
