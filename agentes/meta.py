# Etapa 3 - Agente Meta Ads: busca campanhas e insights e gera os alertas.
# Entrada: /mnt/files/mapa.json e meta_contas.json   Saída: /mnt/files/review_meta.json
import json, re, time, collections
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ARQ = '/mnt/files'


def meta_run(fuso='America/Sao_Paulo'):
    d = json.load(open(f'{ARQ}/mapa.json'))
    info = json.load(open(f'{ARQ}/meta_contas.json'))
    M = {c['cliente']: c['meta'] for c in d['clientes'] if c['meta']}
    ids = sorted({a for v in M.values() for a in v})

    def one(a):
        out = {'id': a, 'err': [], 'camps': [], 'days': []}
        for _ in range(3):
            r, e = run_composio_tool('METAADS_GET_OBJECT', {'object_id': a, 'fields': ['campaigns.limit(300){effective_status}']})
            if not e:
                out['camps'] = [c['effective_status'] for c in (r['data'].get('campaigns') or {}).get('data', [])]
                break
            time.sleep(1.5)
        else:
            out['err'].append('camp')
        for _ in range(3):
            r, e = run_composio_tool('METAADS_GET_INSIGHTS', {'object_id': a, 'level': 'account', 'date_preset': 'last_30d', 'time_increment': 1,
                                                              'fields': ['spend', 'actions', 'date_start'], 'limit': 100})
            if not e:
                dd = r['data']
                out['days'] = (dd.get('data') if isinstance(dd, dict) else dd) or []
                break
            time.sleep(1.5)
        else:
            out['err'].append('ins')
        return out

    with ThreadPoolExecutor(16) as ex:
        raw = {x['id']: x for x in ex.map(one, ids)}

    T = datetime.now(ZoneInfo(fuso)).date()
    f = lambda n: (T - timedelta(days=n)).isoformat()
    W = (f(7), f(1))
    P = (f(14), f(8))

    def leads(acts):
        return sum(float(a.get('value', 0)) for a in (acts or []) if a['action_type'] in ('onsite_conversion.messaging_conversation_started_7d', 'lead'))

    STAT = {2: ('critico', 'Conta desativada'), 3: ('critico', 'Conta com pagamento pendente (bloqueada)'), 7: ('atencao', 'Conta em revisão de risco'),
            8: ('atencao', 'Pagamento pendente de liquidação'), 9: ('atencao', 'Conta em período de carência de pagamento'),
            100: ('atencao', 'Conta em encerramento'), 101: ('critico', 'Conta encerrada')}
    clients, notrun = [], []
    for cl, accids in M.items():
        accs = []
        for a in accids:
            if a not in raw:
                continue
            x, i, days = raw[a], info[a], raw[a]['days']
            sp = lambda r0, r1: sum(float(dd.get('spend', 0)) for dd in days if r0 <= dd['date_start'] <= r1)
            ld = lambda r0, r1: sum(leads(dd.get('actions')) for dd in days if r0 <= dd['date_start'] <= r1)
            s30 = sum(float(dd.get('spend', 0)) for dd in days)
            on = sum(1 for c in x['camps'] if c == 'ACTIVE')
            fsd = (i.get('funding_source_details') or {}).get('display_string') or ''
            saldo = None
            if i.get('is_prepay_account'):
                m = re.search(r'R\$\s?([\d\.,]+)', fsd)
                saldo = float(m.group(1).replace('.', '').replace(',', '.')) if m else 0.0
            pag = 'Pré-pago' if i.get('is_prepay_account') else ('Cartão *' + fsd.split('*')[-1] if '*' in fsd else 'Sem forma de pagamento')
            accs.append(dict(name=i.get('name', a), status=i.get('account_status'), on=on, s7=sp(*W), sp7=sp(*P), s30=s30, l7=ld(*W), lp7=ld(*P),
                             saldo=saldo, pag=pag, err=x['err'], running=(on > 0 or s30 > 0 or bool(x['err']))))
        run = [a for a in accs if a['running']]
        if not run:
            notrun.append(cl)
            continue
        iss = []
        for a in run:
            tag = (' [' + a['name'] + ']') if len(run) > 1 else ''
            if a['err']:
                iss.append(('aviso', 'Falha ao consultar (' + ', '.join(a['err']) + ')' + tag))
            if a['status'] in STAT:
                iss.append((STAT[a['status']][0], STAT[a['status']][1] + tag))
            daily = a['s7'] / 7
            if a['on'] == 0 and not a['err']:
                iss.append(('critico', 'Nenhuma campanha ativa (gastou R$ %.0f em 30 dias)' % a['s30'] + tag))
            elif a['s7'] == 0 and a['status'] == 1 and not a['err']:
                iss.append(('critico', 'Campanhas ativas sem gasto nos últimos 7 dias' + tag))
            if a['saldo'] is not None and a['on'] > 0:
                if a['saldo'] <= 1:
                    iss.append(('critico', 'Saldo pré-pago esgotado' + tag))
                elif daily > 0 and a['saldo'] / daily < 1:
                    iss.append(('critico', 'Saldo para menos de 1 dia (R$ %.2f)' % a['saldo'] + tag))
                elif daily > 0 and a['saldo'] / daily < 3:
                    iss.append(('atencao', 'Saldo para ~%.1f dias (R$ %.2f)' % (a['saldo'] / daily, a['saldo']) + tag))
            if a['s7'] >= 50 and a['l7'] == 0:
                iss.append(('atencao', 'R$ %.0f gastos em 7 dias sem nenhum lead/conversa' % a['s7'] + tag))
            elif a['l7'] >= 3 and a['lp7'] >= 3 and a['sp7'] > 0:
                c1, c0 = a['s7'] / a['l7'], a['sp7'] / a['lp7']
                if c1 > c0 * 1.5:
                    iss.append(('aviso', 'Custo por lead subiu %d%% (R$ %.2f → R$ %.2f)' % (round((c1 / c0 - 1) * 100), c0, c1) + tag))
        seen = set()
        iss = [i for i in iss if not (i[1] in seen or seen.add(i[1]))]
        lv = [i[0] for i in iss]
        level = 'critico' if 'critico' in lv else 'atencao' if 'atencao' in lv else 'aviso' if 'aviso' in lv else 'ok'
        s7 = sum(a['s7'] for a in run)
        l7 = sum(a['l7'] for a in run)
        sal = [a['saldo'] for a in run if a['saldo'] is not None]
        clients.append(dict(client=cl, level=level, issues=[{'level': l, 'text': t} for l, t in iss], spend7=round(s7, 2),
                            spend30=round(sum(a['s30'] for a in run), 2), leads7=int(l7), cpl7=round(s7 / l7, 2) if l7 else None,
                            saldo=round(sum(sal), 2) if sal else None, pagamento=' / '.join(sorted({a['pag'] for a in run})),
                            camp_on=sum(a['on'] for a in run), contas=len(run)))
    out = {'clients': clients, 'not_running': notrun, 'no_access': d['meta_sem_acesso'], 'window_7d': list(W)}
    json.dump(out, open(f'{ARQ}/review_meta.json', 'w'), ensure_ascii=False)
    return dict(clientes=len(clients), niveis=dict(collections.Counter(c['level'] for c in clients)), sem_acesso=d['meta_sem_acesso'])
