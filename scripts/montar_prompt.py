#!/usr/bin/env python3
"""Monta o prompt final da tarefa agendada a partir do config.env.

Uso:
    python scripts/montar_prompt.py              # lê config.env
    python scripts/montar_prompt.py outro.env    # lê outro arquivo

Gera prompt.final.md na raiz do repositório, já com:
- seus dados no lugar dos {{CAMPOS}};
- só as instruções da fonte de clientes escolhida (clickup, google_sheets ou csv);
- o código dos agentes (pasta agentes/) embutido;
- no modo csv, a lista de clientes do clientes.csv embutida.
Sem dependências externas.
"""
import csv
import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
MODELO = RAIZ / "prompt" / "revisao-diaria.md"
SAIDA = RAIZ / "prompt.final.md"
FONTES = {"clickup": "ClickUp", "google_sheets": "Planilha", "csv": "Planilha"}
EXEMPLOS = ("000000000", "COLE_AQUI", "Sua Empresa", "Seu Nome")


def ler_env(caminho: Path) -> dict:
    valores = {}
    for n, linha in enumerate(caminho.read_text(encoding="utf-8").splitlines(), 1):
        linha = linha.strip()
        if not linha or linha.startswith("#"):
            continue
        if "=" not in linha:
            sys.exit(f"{caminho.name}:{n}: linha sem '=': {linha}")
        chave, valor = linha.split("=", 1)
        valor = valor.strip()
        if valor.startswith('"'):
            m = re.match(r'"((?:[^"\\]|\\.)*)"', valor)
            if not m:
                sys.exit(f"{caminho.name}:{n}: aspas não fechadas")
            valor = m.group(1).replace('\\"', '"')
        else:
            valor = valor.split("#", 1)[0].strip()
        valores[chave.strip()] = valor
    return valores


def _ids(texto: str) -> list:
    return [x.strip() for x in re.split(r"[,;\s]+", texto or "") if x.strip()]


def _bool(texto: str):
    t = (texto or "").strip().lower()
    if t in ("sim", "s", "true", "1", "yes"):
        return True
    if t in ("não", "nao", "n", "false", "0", "no"):
        return False
    return None


def ler_csv(caminho: Path) -> list:
    if not caminho.exists():
        sys.exit(f"FONTE_CLIENTES=csv, mas não achei {caminho.name}. Copie modelos/clientes.exemplo.csv para clientes.csv e preencha.")
    texto = caminho.read_text(encoding="utf-8-sig")
    sep = ";" if texto.splitlines()[0].count(";") > texto.splitlines()[0].count(",") else ","
    clientes = []
    for linha in csv.DictReader(texto.splitlines(), delimiter=sep):
        linha = {(k or "").strip().lower(): (v or "").strip() for k, v in linha.items()}
        if not linha.get("cliente"):
            continue
        if _bool(linha.get("ativo")) is False or linha.get("ativo", "").lower() == "inativo":
            continue
        clientes.append({
            "cliente": linha["cliente"],
            "grupo": linha.get("grupo") or "Sem grupo",
            "google_ids": _ids(linha.get("google_ads_ids")),
            "meta_ids": _ids(linha.get("meta_ads_ids")),
            "contrata_google": _bool(linha.get("contrata_google")),
        })
    if not clientes:
        sys.exit(f"{caminho.name} não tem nenhum cliente ativo.")
    return clientes


def main() -> None:
    env = RAIZ / (sys.argv[1] if len(sys.argv) > 1 else "config.env")
    if not env.exists():
        sys.exit(f"Não achei {env.name}. Copie config.example.env para config.env e preencha.")
    v = ler_env(env)

    fonte = v.get("FONTE_CLIENTES", "").strip().lower()
    if fonte not in FONTES:
        sys.exit("FONTE_CLIENTES precisa ser clickup, google_sheets ou csv.")
    v["FONTE_CLIENTES"] = fonte
    v.setdefault("FONTE_ROTULO", FONTES[fonte])
    for k in ("USAR_GOOGLE", "USAR_META"):
        v[k] = "sim" if _bool(v.get(k, "sim")) is not False else "nao"
        v["PY_" + k] = "True" if v[k] == "sim" else "False"
    if v["USAR_GOOGLE"] == "nao" and v["USAR_META"] == "nao":
        sys.exit("Ligue pelo menos um canal (USAR_GOOGLE ou USAR_META).")
    v["PUBLICAR_PAINEL"] = "sim" if v.get("PAINEL_ARTIFACT_SLUG") else "nao"
    if fonte == "google_sheets" and not v.get("PLANILHA_ID"):
        sys.exit("FONTE_CLIENTES=google_sheets precisa de PLANILHA_ID.")
    if fonte == "clickup" and not v.get("CLICKUP_LISTA_ID"):
        sys.exit("FONTE_CLIENTES=clickup precisa de CLICKUP_LISTA_ID.")

    texto = MODELO.read_text(encoding="utf-8")

    # Blocos condicionais {{#SE CHAVE=valor}} ... {{/SE}}
    def cond(m):
        chave, valor, corpo = m.group(1), m.group(2), m.group(3)
        return corpo if v.get(chave, "").lower() == valor.lower() else ""
    texto = re.sub(r"\{\{#SE (\w+)=(\w+)\}\}(.*?)\{\{/SE\}\}", cond, texto, flags=re.S)
    texto = re.sub(r"\n{3,}", "\n\n", texto)

    faltando = sorted(set(re.findall(r"\{\{([A-Z_]+)\}\}", texto)) - set(v))
    if faltando:
        sys.exit("Faltam no config: " + ", ".join(faltando))
    texto = re.sub(r"\{\{([A-Z_]+)\}\}", lambda m: v[m.group(1)], texto)

    if "@@CLIENTES_CSV@@" in texto:
        clientes = ler_csv(RAIZ / "clientes.csv")
        texto = texto.replace("@@CLIENTES_CSV@@", json.dumps(clientes, ensure_ascii=False, indent=1))
        print(f"{len(clientes)} clientes ativos embutidos do clientes.csv.")

    texto = re.sub(r"@@ARQUIVO ([\w/.\-]+)@@", lambda m: (RAIZ / m.group(1)).read_text(encoding="utf-8").rstrip(), texto)

    SAIDA.write_text(texto, encoding="utf-8")
    print(f"OK: {SAIDA.name} gerado ({len(texto)} caracteres). Fonte de clientes: {fonte}.")
    avisos = [k for k, x in v.items() if any(e in x for e in EXEMPLOS)]
    if avisos:
        print("Atenção, parecem ainda estar com valor de exemplo: " + ", ".join(avisos))


if __name__ == "__main__":
    main()
