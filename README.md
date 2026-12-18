# Revisão diária Google Ads + Meta Ads com agentes de IA

Automação para o **Claude** (tarefa agendada) que, todo dia útil, revisa as contas de anúncio de todos os clientes ativos e entrega o que precisa de ação hoje.

Funciona como uma pequena "equipe virtual":

- **Agente Google Ads**: campanhas ativas, gasto, saldo pré-pago, conta suspensa, campanha encerrada ou sem anúncios, anúncios reprovados.
- **Agente Meta Ads**: campanhas ativas, gasto, saldo pré-pago, conta bloqueada ou em carência, gasto sem leads, custo por lead subindo.
- **Agente coordenador**: junta as duas frentes por cliente e por grupo, classifica em **Crítico / Atenção / Aviso / OK**, atualiza um **painel** e manda um resumo com as ações prioritárias do dia.

Ele **só lê**: não pausa campanha, não mexe em orçamento e não altera nada no ClickUp nem na planilha.

![Fluxo: fonte de clientes → coordenador → agentes Google e Meta → painel](docs/fluxo.svg)

---

## O que você precisa

- Plano do Claude com **tarefas agendadas** e **artefatos** (o painel é um artefato; sem ele você recebe só a mensagem de resumo).
- Conta no **[Composio](https://composio.dev)** conectada ao Claude, com:
  - **Google Ads** conectado: uma conexão por conta gerenciadora (MCC) ou conta avulsa que você quer revisar;
  - **Meta Ads** conectado com um usuário que tenha acesso às contas de anúncio.
- **Uma fonte de clientes**, à sua escolha:

| Fonte | Quando usar | Conector extra |
|---|---|---|
| `google_sheets` | Você tem (ou quer criar) uma planilha com clientes e IDs das contas | Google Sheets |
| `csv` | Lista fixa: você manda o arquivo uma vez e ela vai junto no prompt | nenhum |
| `clickup` | Seus clientes ativos já estão numa lista do ClickUp | ClickUp (+ Google Sheets se quiser informar IDs) |

As conexões são **suas**: o repositório não guarda nenhum token, ID ou dado de cliente.

---

## Configuração (uns 15 minutos)

### 1. Monte sua lista de clientes

Use o modelo [`modelos/clientes.exemplo.csv`](modelos/clientes.exemplo.csv):

| cliente | grupo | google_ads_ids | meta_ads_ids | ativo | contrata_google |
|---|---|---|---|---|---|
| Loja Exemplo | Time A | 123-456-7890 | act_111111111111111 | sim | sim |
| Clínica Modelo | Time A | | act_222222222222222 | sim | não |

- **IDs vazios** = o agente procura a conta pelo nome do cliente. Funciona bem quando o nome da conta parece com o do cliente; para ter certeza, informe o ID.
- Vários IDs na mesma célula: separe por `;`.
- `ativo = não` tira o cliente da revisão.
- `contrata_google` só serve para destacar quem paga por Google Ads mas está sem campanha rodando.

Detalhes e onde achar cada ID: [`docs/configuracao.md`](docs/configuracao.md).

- **google_sheets**: suba isso para uma planilha do Google e copie o ID da URL.
- **csv**: salve como `clientes.csv` na raiz do repositório.
- **clickup**: pule esta etapa (ou use a planilha só para os IDs).

### 2. Preencha o config e gere o prompt

```bash
cp config.example.env config.env
# edite config.env
python scripts/montar_prompt.py
```

O script gera `prompt.final.md` com seus dados, só as instruções da fonte que você escolheu e o código dos agentes embutido. Ele avisa se faltar algo. Só precisa de Python 3, sem instalar nada.

### 3. (Opcional) Crie o painel

Numa conversa no Claude, anexe `painel/index.html` e `painel/data.exemplo.json` e peça:

> Publique um artefato chamado "Revisão Diária Google + Meta" com o index.html anexado e o data.exemplo.json como data.json. Me passe o slug e o link.

Coloque o slug e o link em `PAINEL_ARTIFACT_SLUG` e `PAINEL_URL` no `config.env` e rode o passo 2 de novo.

### 4. Crie a tarefa agendada

Numa conversa no Claude com o Composio (e o Google Sheets ou ClickUp, se usar) ligados, peça:

> Crie uma tarefa agendada chamada "Revisão diária Google + Meta", de segunda a sexta às 8h50 (horário de Brasília), com os conectores Composio e Google Sheets, usando exatamente este prompt: *(cole o conteúdo de `prompt.final.md`)*

### 5. Teste

Rode a tarefa uma vez manualmente. A primeira execução mostra no fim quem ficou de fora: contas não encontradas pelo nome e IDs sem acesso. Use isso para completar os IDs na sua planilha.

---

## Como os alertas são classificados

| Nível | Exemplos |
|---|---|
| **Crítico** | saldo esgotado ou para menos de 1 dia, conta suspensa ou bloqueada, nenhuma campanha ativa, campanhas ativas sem gasto em 7 dias, campanha sem anúncios |
| **Atenção** | saldo para 1 a 3 dias, anúncio reprovado rodando, R$ 50+ gastos em 7 dias sem nenhum lead/conversa, conta Meta em revisão ou carência |
| **Aviso** | anúncio limitado, custo por lead 50% maior que na semana anterior, falha pontual de consulta, conta parada quando o cliente tem outra rodando |
| **OK** | rodando sem alerta |

Um cliente só entra na revisão de um canal se rodou nele nos últimos 30 dias (campanha ativa ou gasto). O nível geral é o pior entre Google e Meta.

---

## Estrutura

```
prompt/revisao-diaria.md     instruções do coordenador (modelo com {{CAMPOS}})
agentes/mapeamento.py        liga cada cliente às contas Google e Meta (por ID ou nome)
agentes/google.py            agente Google Ads
agentes/meta.py              agente Meta Ads
agentes/coordenador.py       junta tudo e gera o data.json do painel
painel/index.html            painel (lê data.json)
painel/data.exemplo.json     dados fictícios para ver o painel
modelos/clientes.exemplo.csv modelo da planilha de clientes
scripts/montar_prompt.py     monta o prompt final a partir do config.env
tests/teste_simulado.py      roda o fluxo inteiro com contas falsas
docs/configuracao.md         campos do config, IDs, ClickUp e problemas comuns
```

O código dos agentes roda no **workbench remoto do Composio** (Python com acesso às ferramentas do Google Ads e do Meta Ads). Para mexer nas regras, edite `agentes/*.py`, rode `python tests/teste_simulado.py` e gere o prompt de novo.

`config.env`, `clientes.csv`, `prompt.final.md` e `painel/data.json` ficam fora do Git para seus dados não irem para o repositório.
