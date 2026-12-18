#!/usr/bin/env python3
"""Roda o fluxo inteiro (mapeamento -> Google -> Meta -> coordenador) com respostas
falsas do Composio, sem tocar em nenhuma conta real. Útil para conferir mudanças no código.

Uso:  python tests/teste_simulado.py            (mostra o resumo)
      python tests/teste_simulado.py --exemplo  (também regrava painel/data.exemplo.json)
"""
import json
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
HOJE = date.today()
DIAS = [(HOJE - timedelta(days=i)).isoformat() for i in range(1, 31)]

# Contas falsas
SUBS = {
    "mcc_a": [
        {"customer_id": "1234567890", "descriptive_name": "Loja Exemplo", "status": "ENABLED"},
        {"customer_id": "9876543210", "descriptive_name": "Construtora Fictícia - Busca", "status": "ENABLED"},
        {"customer_id": "1112223334", "descriptive_name": "Construtora Fictícia - PMax", "status": "ENABLED"},
    ],
    "mcc_b": [
        {"customer_id": "4445556667", "descriptive_name": "Padaria Teste LTDA", "status": "ENABLED"},
        {"customer_id": "7778889990", "descriptive_name": "Ótica Suspensa", "status": "ENABLED"},
    ],
}
# gasto diário (R$), campanhas ativas, saldo pré-pago (None = cartão)
PERFIL = {
    "1234567890": (120, 2, 90),      # saldo para menos de 1 dia
    "9876543210": (80, 1, None),     # ok
    "1112223334": (0, 0, None),      # parada, mas cliente tem outra conta rodando
    "4445556667": (40, 1, 100),      # saldo para ~2,5 dias
}
META = [
    {"id": "act_111111111111111", "name": "Loja Exemplo", "account_status": 1, "is_prepay_account": True,
     "funding_source_details": {"display_string": "Saldo disponível (R$0,50 BRL)"}},
    {"id": "act_222222222222222", "name": "Clínica Modelo", "account_status": 3, "is_prepay_account": False,
     "funding_source_details": {"display_string": "Visa *1234"}},
    {"id": "act_444444444444444", "name": "Padaria Teste", "account_status": 1, "is_prepay_account": False,
     "funding_source_details": {"display_string": "Mastercard *9876"}},
]
META_PERFIL = {"act_111111111111111": (60, 4), "act_222222222222222": (30, 2), "act_444444444444444": (50, 1)}


def fake(slug, args, account=None):
    if slug == "GOOGLEADS_LIST_SUB_ACCOUNTS":
        return {"data": {"sub_accounts": SUBS.get(account, [])}}, None
    if slug == "GOOGLEADS_SEARCH_STREAM_GAQL":
        cid, q = args["customer_id"], args["query"]
        if cid == "7778889990":
            return None, "CUSTOMER_NOT_ENABLED"
        if "customer.status" in q:
            return {"data": {"results": [{"customer": {"status": "ENABLED"}}]}}, None
        gasto, camps, saldo = PERFIL[cid]
        if "FROM campaign" in q:
            return {"data": {"results": [{"campaign": {"name": f"Campanha {i}", "status": "ENABLED", "primaryStatus": "ELIGIBLE",
                                                       "primaryStatusReasons": []}} for i in range(camps)]
                             + [{"campaign": {"name": "Antiga", "status": "PAUSED"}}]}}, None
        if "metrics.cost_micros" in q:
            n = 14 if "LAST_14" in q else 30 if "LAST_30" in q else HOJE.day - 1
            return {"data": {"results": [{"segments": {"date": d}, "metrics": {"costMicros": str(gasto * 10**6)}} for d in DIAS[:n]]}}, None
        if "account_budget" in q:
            if saldo is None:
                return {"data": {"results": []}}, None
            return {"data": {"results": [{"accountBudget": {"approvedStartDateTime": "2026-01-01", "approvedSpendingLimitMicros": str((saldo + 1000) * 10**6),
                                                            "amountServedMicros": str(1000 * 10**6)}}]}}, None
        if "ad_group_ad" in q:
            return {"data": {"results": []}}, None
    if slug == "METAADS_GET_AD_ACCOUNTS":
        return {"data": {"data": META}}, None
    if slug == "METAADS_GET_OBJECT":
        _, camps = META_PERFIL[args["object_id"]]
        return {"data": {"campaigns": {"data": [{"effective_status": "ACTIVE"}] * camps}}}, None
    if slug == "METAADS_GET_INSIGHTS":
        gasto, camps = META_PERFIL[args["object_id"]]
        leads = 0 if args["object_id"] == "act_444444444444444" else 2
        return {"data": {"data": [{"date_start": d, "spend": str(gasto),
                                   "actions": [{"action_type": "lead", "value": str(leads)}]} for d in DIAS]}}, None
    return None, "slug desconhecido: " + slug


CLIENTES = [
    {"cliente": "Loja Exemplo", "grupo": "Time A", "google_ids": ["123-456-7890"], "meta_ids": ["111111111111111"], "contrata_google": True},
    {"cliente": "Clínica Modelo", "grupo": "Time A", "google_ids": [], "meta_ids": ["act_222222222222222"], "contrata_google": False},
    {"cliente": "Construtora Fictícia", "grupo": "Time B", "google_ids": [], "meta_ids": [], "contrata_google": True},
    {"cliente": "Padaria Teste", "grupo": "Time B", "google_ids": [], "meta_ids": [], "contrata_google": None},
    {"cliente": "Ótica Suspensa", "grupo": "Time C", "google_ids": [], "meta_ids": [], "contrata_google": True},
    {"cliente": "Cliente Sem Conta", "grupo": "", "google_ids": ["5556667778"], "meta_ids": [], "contrata_google": True},
]


def main():
    pasta = tempfile.mkdtemp()
    ns = {"run_composio_tool": fake}
    for nome in ("mapeamento", "google", "meta", "coordenador"):
        src = (RAIZ / "agentes" / f"{nome}.py").read_text(encoding="utf-8").replace("ARQ = '/mnt/files'", f"ARQ = {pasta!r}")
        exec(compile(src, nome, "exec"), ns)
    json.dump(CLIENTES, open(f"{pasta}/clientes.json", "w"), ensure_ascii=False)
    print("mapear:", ns["mapear"](google_logins=["mcc_a", "mcc_b"], palavras_ignorar="ltda"))
    while True:
        feitos, faltam = ns["google_fetch"](deadline=60)
        if not faltam:
            break
    print("google:", ns["google_process"]())
    print("meta:", ns["meta_run"]())
    print("coordenador:", ns["coordenar"](fonte="Planilha", grupo_rotulo="Time"))
    painel = json.load(open(f"{pasta}/painel.json"))

    # Conferências
    por = {r["c"]: r for r in painel["rows"]}
    assert por["Loja Exemplo"]["lv"] == "critico", por["Loja Exemplo"]
    assert any("menos de 1 dia" in t for t in por["Loja Exemplo"]["g"]["al"])
    assert any("esgotado" in t for t in por["Loja Exemplo"]["m"]["al"])
    assert por["Clínica Modelo"]["m"]["lv"] == "critico" and por["Clínica Modelo"]["g"] is None
    assert por["Construtora Fictícia"]["lv"] == "aviso", por["Construtora Fictícia"]
    assert por["Padaria Teste"]["g"]["lv"] == "atencao" and por["Padaria Teste"]["m"]["lv"] == "atencao"
    assert por["Ótica Suspensa"]["g"]["al"] == ["Conta suspensa"]
    assert ["Cliente Sem Conta (5556667778)", "Google: ID informado sem acesso no conector"] in painel["pul"]
    print("OK: todas as conferências passaram.")

    if "--exemplo" in sys.argv:
        (RAIZ / "painel" / "data.exemplo.json").write_text(json.dumps(painel, ensure_ascii=False, indent=1), encoding="utf-8")
        print("painel/data.exemplo.json regravado.")


if __name__ == "__main__":
    main()
