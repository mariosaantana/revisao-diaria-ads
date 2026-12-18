# Etapa 2 - Agente Google Ads: busca dados das contas e gera os alertas.
# Entrada: /mnt/files/mapa.json   Saída: /mnt/files/review_google.json
import json, os, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ARQ = '/mnt/files'
RAW = f'{ARQ}/raw_google.json'
QS = {
    'camp': "SELECT campaign.id, campaign.name, campaign.status, campaign.primary_status, campaign.primary_status_reasons FROM campaign WHERE campaign.status != 'REMOVED'",
    'spend': "SELECT segments.date, metrics.cost_micros FROM customer WHERE segments.date DURING THIS_MONTH",
    'spend14': "SELECT segments.date, metrics.cost_micros FROM customer WHERE segments.date DURING LAST_14_DAYS",
    'spend30': "SELECT segments.date, metrics.cost_micros FROM customer WHERE segments.date DURING LAST_30_DAYS",
    'budget': "SELECT account_budget.status, account_budget.approved_start_date_time, account_budget.approved_end_date_time, account_budget.approved_spending_limit_micros, account_budget.approved_spending_limit_type, account_budget.adjusted_spending_limit_micros, account_budget.amount_served_micros FROM account_budget",
    'bad': "SELECT campaign.name, ad_group.name, ad_group.status, ad_group_ad.status, ad_group_ad.policy_summary.approval_status, ad_group_ad.policy_summary.policy_topic_entries FROM ad_group_ad WHERE ad_group_ad.policy_summary.approval_status IN ('DISAPPROVED','APPROVED_LIMITED') AND ad_group_ad.status != 'REMOVED' AND campaign.status = 'ENABLED'",
}


def _contas():
    d = json.load(open(f'{ARQ}/mapa.json'))
    return [a for m in d['clientes'] for a in m['google'] if a['status'] == 'ENABLED']


def google_fetch(deadline=140, threads=24):
    """Rode em células de até 180s. Repita até o segundo número (faltam) ser 0."""
    t0 = time.time()
    raw = json.load(open(RAW)) if os.path.exists(RAW) else {}
    todo = [a for a in _contas() if a['cid'] not in raw]

    def one(a):
        if time.time() - t0 > deadline:
            return None
        out = {'q': {}, 'errors': []}
        for k, q in QS.items():
            res = None
            for _ in range(3):
                args = {'query': q, 'customer_id': a['cid']}
                r, e = run_composio_tool('GOOGLEADS_SEARCH_STREAM_GAQL', args, account=a['login']) if a['login'] else run_composio_tool('GOOGLEADS_SEARCH_STREAM_GAQL', args)
                if not e:
                    res = r['data'].get('results', [])
                    break
                time.sleep(1.5)
            if res is None:
                out['errors'].append(k)
                res = []
            out['q'][k] = res
        return a['cid'], out

    with ThreadPoolExecutor(threads) as ex:
        for x in ex.map(one, todo):
            if x:
                raw[x[0]] = x[1]
    json.dump(raw, open(RAW, 'w'))
    return len(raw), len([a for a in _contas() if a['cid'] not in raw])


def google_process(fuso='America/Sao_Paulo'):
    d = json.load(open(f'{ARQ}/mapa.json'))
    raw = json.load(open(RAW)) if os.path.exists(RAW) else {}
    matched = [m for m in d['clientes'] if m['google']]

    def running(m):
        for a in m['google']:
            if a['status'] == 'SUSPENDED':
                return True
            o = raw.get(a['cid'])
            if a['status'] != 'ENABLED' or not o:
                continue
            if 'camp' in o['errors'] or 'spend30' in o['errors']:
                return True
            if any(r['campaign']['status'] == 'ENABLED' for r in o['q'].get('camp', [])):
                return True
            if sum(int(r['metrics'].get('costMicros') or 0) for r in o['q'].get('spend30', [])) > 0:
                return True
        return False

    not_running = [[m['cliente'], bool(m.get('contrata_google'))] for m in matched if not running(m)]
    matched = [m for m in matched if running(m)]
    now = datetime.now(ZoneInfo(fuso))
    TODAY = now.date()
    W0 = (TODAY - timedelta(days=7)).isoformat()
    W1 = (TODAY - timedelta(days=1)).isoformat()
    micros = lambda x: int(x or 0) / 1e6
    REAS = {'HAS_ADS_DISAPPROVED': 'Anúncio reprovado (sinalizado pelo Google)', 'CALL_EXTENSION_DISAPPROVED': 'Extensão de chamada reprovada',
            'HAS_ADS_LIMITED_BY_POLICY': 'Anúncio limitado por política', 'HAS_ASSET_GROUPS_LIMITED_BY_POLICY': 'Grupo de recursos limitado por política',
            'HAS_ASSET_GROUPS_DISAPPROVED': 'Grupo de recursos reprovado', 'MISSING_LEAD_FORM_EXTENSION': 'Sem extensão de formulário',
            'MISSING_CALL_EXTENSION': 'Sem extensão de chamada', 'NO_AD_GROUPS': 'Campanha sem grupos de anúncios', 'NO_AD_GROUP_ADS': 'Campanha sem anúncios'}
    SOFT = {'HAS_ADS_DISAPPROVED', 'CALL_EXTENSION_DISAPPROVED', 'HAS_ADS_LIMITED_BY_POLICY', 'HAS_ASSET_GROUPS_LIMITED_BY_POLICY',
            'HAS_ASSET_GROUPS_DISAPPROVED', 'MISSING_LEAD_FORM_EXTENSION', 'MISSING_CALL_EXTENSION'}
    STAT = {'SUSPENDED': 'Conta suspensa', 'CANCELED': 'Conta cancelada', 'CLOSED': 'Conta fechada'}

    clients = []
    for m in matched:
        cl = {'client': m['cliente'], 'grupo': m['grupo'], 'level': 'ok', 'issues': [], 'spend7': 0.0, 'spendM': 0.0,
              'camp_on': 0, 'camp_off': 0, 'ads_bad': 0, 'saldo': None, 'pagamento': [], 'accounts': []}
        for a in m['google']:
            o = raw.get(a['cid'], {'q': {}, 'errors': ['sem dados']})
            q = {k: o['q'].get(k, []) for k in ('camp', 'spend', 'spend14', 'budget', 'bad')}
            acc = {'cid': a['cid'], 'gname': a['gname'], 'status': a['status'], 'camp_on': 0, 'camp_off': 0,
                   'spend7': 0.0, 'spendM': 0.0, 'pagamento': '—', 'saldo': None, 'ads_bad': 0}
            if a['status'] != 'ENABLED':
                cl['issues'].append(('critico', STAT.get(a['status'], a['status'])))
                cl['accounts'].append(acc)
                continue
            if o['errors']:
                cl['issues'].append(('aviso', 'Falha ao consultar (' + ', '.join(o['errors']) + ')'))
            days = {}
            for r in q['spend14'] + q['spend']:
                days[r['segments']['date']] = micros(r['metrics'].get('costMicros'))
            acc['spend7'] = sum(v for dd, v in days.items() if W0 <= dd <= W1)
            acc['spendM'] = sum(micros(r['metrics'].get('costMicros')) for r in q['spend'])
            on = [r['campaign'] for r in q['camp'] if r['campaign']['status'] == 'ENABLED']
            acc['camp_on'] = len(on)
            acc['camp_off'] = len(q['camp']) - len(on)
            bs = sorted([r['accountBudget'] for r in q['budget']], key=lambda x: x.get('approvedStartDateTime', ''))
            if not bs:
                acc['pagamento'] = 'Cartão / sem orçamento de conta'
            else:
                b = bs[-1]
                lim = micros(b.get('adjustedSpendingLimitMicros') or b.get('approvedSpendingLimitMicros'))
                srv = micros(b.get('amountServedMicros'))
                if b.get('approvedSpendingLimitType') == 'INFINITE':
                    acc['pagamento'] = 'Faturamento sem limite'
                elif lim > 0:
                    left = round(lim - srv, 2)
                    acc['pagamento'] = 'Pré-pago'
                    acc['saldo'] = left
                    daily = acc['spend7'] / 7
                    if left <= 0.5:
                        cl['issues'].append(('critico', 'Saldo esgotado'))
                    elif daily > 0 and left / daily < 1:
                        cl['issues'].append(('critico', 'Saldo para menos de 1 dia (R$ %.2f)' % left))
                    elif daily > 0 and left / daily < 3:
                        cl['issues'].append(('atencao', 'Saldo para ~%.1f dias (R$ %.2f)' % (left / daily, left)))
                else:
                    acc['pagamento'] = 'Pré-pago (limite zerado)'
                    acc['saldo'] = 0.0
                    if acc['spend7'] > 0:
                        cl['issues'].append(('atencao', 'Orçamento de conta com limite R$ 0 — conferir saldo'))
            for c in on:
                reasons = set(c.get('primaryStatusReasons', []))
                if c.get('primaryStatus') == 'ENDED' or 'CAMPAIGN_ENDED' in reasons:
                    cl['issues'].append(('critico', 'Campanha ativa mas encerrada: ' + c['name']))
                for r in ('NO_AD_GROUPS', 'NO_AD_GROUP_ADS'):
                    if r in reasons:
                        cl['issues'].append(('critico', REAS[r] + ': ' + c['name']))
                for r in reasons & SOFT:
                    cl['issues'].append(('aviso', REAS[r]))
            if not on:
                cl['issues'].append(('critico', 'Nenhuma campanha ativa'))
            elif acc['spend7'] == 0:
                cl['issues'].append(('critico', 'Campanhas ativas sem gasto nos últimos 7 dias'))
            for x in q['bad']:
                ag = x['adGroupAd']
                topics = ', '.join(t['topic'] for t in ag.get('policySummary', {}).get('policyTopicEntries', [])) or '—'
                stt = ag['policySummary']['approvalStatus']
                live = x['adGroup']['status'] == 'ENABLED' and ag['status'] == 'ENABLED'
                cl['issues'].append(('atencao' if live else 'aviso', 'Anúncio ' + ('reprovado' if stt == 'DISAPPROVED' else 'limitado') + ' (' + topics + ')'))
            acc['ads_bad'] = len(q['bad'])
            for k in ('spend7', 'spendM', 'camp_on', 'camp_off', 'ads_bad'):
                cl[k] += acc[k]
            cl['accounts'].append(acc)
        # Se o cliente tem outra conta rodando bem, problemas de uma conta parada viram aviso
        run_ok = [a for a in cl['accounts'] if a['status'] == 'ENABLED' and a['camp_on'] > 0 and a['spend7'] > 0]
        new = []
        for lvl, txt in cl['issues']:
            if lvl == 'critico' and run_ok and len(cl['accounts']) > 1 and txt.startswith(('Nenhuma campanha ativa', 'Campanhas ativas sem gasto', 'Saldo esgotado')):
                lvl, txt = 'aviso', txt + ' (cliente tem outra conta rodando)'
            if lvl == 'critico' and run_ok and txt.startswith('Campanha ativa mas encerrada'):
                lvl = 'aviso'
            new.append({'level': lvl, 'text': txt})
        seen = set()
        cl['issues'] = [i for i in new if not (i['text'] in seen or seen.add(i['text']))]
        lv = [i['level'] for i in cl['issues']]
        cl['level'] = 'critico' if 'critico' in lv else 'atencao' if 'atencao' in lv else 'aviso' if 'aviso' in lv else 'ok'
        saldos = [a['saldo'] for a in cl['accounts'] if a.get('saldo') is not None]
        cl['saldo'] = round(sum(saldos), 2) if saldos else None
        cl['pagamento'] = sorted({a['pagamento'] for a in cl['accounts'] if a['status'] == 'ENABLED'})
        clients.append(cl)

    order = {'critico': 0, 'atencao': 1, 'aviso': 2, 'ok': 3}
    clients.sort(key=lambda c: (order[c['level']], c['client'].lower()))
    out = {'generated_at': now.isoformat(timespec='minutes'), 'window_7d': [W0, W1], 'clients': clients,
           'skipped': d['sem_google'], 'no_access': d['google_sem_acesso'], 'not_running': not_running}
    json.dump(out, open(f'{ARQ}/review_google.json', 'w'), ensure_ascii=False)
    import collections
    return dict(clientes=len(clients), niveis=dict(collections.Counter(c['level'] for c in clients)),
                grupos=dict(collections.Counter(c['grupo'] for c in clients)))
