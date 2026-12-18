# Etapa 1 - Mapeamento: liga cada cliente às suas contas Google Ads e Meta Ads.
# Roda no workbench remoto do Composio (onde existe run_composio_tool).
# Entrada: /mnt/files/clientes.json  -> lista de
#   {"cliente": str, "grupo": str, "google_ids": [..] ou [], "meta_ids": [..] ou [], "contrata_google": bool ou null}
#   Lista de IDs vazia = procurar a conta pelo nome do cliente.
# Saída:   /mnt/files/mapa.json e /mnt/files/meta_contas.json
import json, re, unicodedata
from concurrent.futures import ThreadPoolExecutor

ARQ = '/mnt/files'


def _norm(s, ignorar=()):
    s = unicodedata.normalize('NFKD', str(s)).encode('ascii', 'ignore').decode().lower()
    return ''.join(w for w in re.sub(r'[^a-z0-9]+', ' ', s).split() if w not in ignorar)


def _bate(a, b, ign):
    x, y = _norm(a, ign), _norm(b, ign)
    if not x or not y:
        return False
    if x == y:
        return True
    return len(min(x, y, key=len)) >= 6 and (x in y or y in x)


def _cid(x):
    return re.sub(r'\D', '', str(x))


def _act(x):
    x = str(x).strip()
    return x if x.startswith('act_') else 'act_' + re.sub(r'\D', '', x)


def _rodar(slug, args, conta=None):
    return run_composio_tool(slug, args, account=conta) if conta else run_composio_tool(slug, args)


def mapear(google_logins=None, usar_google=True, usar_meta=True, palavras_ignorar=''):
    ign = {_norm(w) for w in re.split(r'[,;]', palavras_ignorar or '') if w.strip()}
    clientes = json.load(open(f'{ARQ}/clientes.json'))

    # Google: todas as contas acessíveis em cada login (MCC) conectado
    idx = {}
    if usar_google:
        def ls(l):
            r, e = _rodar('GOOGLEADS_LIST_SUB_ACCOUNTS', {}, l)
            return l, ({} if e else {_cid(s['customer_id']): s for s in r['data'].get('sub_accounts', [])})
        with ThreadPoolExecutor(5) as ex:
            for l, d in ex.map(ls, google_logins or [None]):
                for cid, s in d.items():
                    idx.setdefault(cid, (l, s))

    # Meta: todas as contas de anúncio acessíveis
    meta, meta_erro = {}, None
    if usar_meta:
        r, e = run_composio_tool('METAADS_GET_AD_ACCOUNTS', {'limit': 1000, 'fields': 'id,name,account_status,is_prepay_account,funding_source_details'})
        if e:
            meta_erro = str(e)[:300]
        else:
            d = r['data']
            meta = {a['id']: a for a in ((d.get('data') if isinstance(d, dict) else d) or [])}
    json.dump(meta, open(f'{ARQ}/meta_contas.json', 'w'), ensure_ascii=False)

    out, sem_google, g_sem_acesso, m_sem_acesso, meta_sem_conta = [], [], [], [], 0
    for c in clientes:
        nome = str(c['cliente']).strip()
        accs = []
        if usar_google:
            if c.get('google_ids'):
                for cid in map(_cid, c['google_ids']):
                    if cid in idx:
                        accs.append((cid, idx[cid][0]))
                    else:
                        g_sem_acesso.append([nome, cid])
            else:
                accs = [(cid, l) for cid, (l, s) in idx.items() if _bate(nome, s.get('descriptive_name', ''), ign)]
                if not accs:
                    sem_google.append(nome)
        mids = []
        if usar_meta and not meta_erro:
            if c.get('meta_ids'):
                mids = [m for m in map(_act, c['meta_ids']) if m in meta]
                if not mids:
                    m_sem_acesso.append(nome)
            else:
                mids = [a for a, i in meta.items() if _bate(nome, i.get('name', ''), ign)]
                if not mids:
                    meta_sem_conta += 1
        out.append(dict(cliente=nome, grupo=str(c.get('grupo') or 'Sem grupo').strip(),
                        contrata_google=c.get('contrata_google'), google=accs, meta=mids))

    # Status real de cada conta Google (contas ENABLED podem estar suspensas)
    def st(a):
        cid, l = a
        s = idx[cid][1]
        status = s.get('status', 'UNKNOWN')
        if status == 'ENABLED':
            r, e = _rodar('GOOGLEADS_SEARCH_STREAM_GAQL', {'query': 'SELECT customer.status FROM customer', 'customer_id': cid}, l)
            if e:
                status = 'SUSPENDED'
            else:
                try:
                    status = r['data']['results'][0]['customer']['status']
                except Exception:
                    pass
        return {'cid': cid, 'login': l, 'status': status, 'gname': s.get('descriptive_name', '')}

    flat = sorted({a for m in out for a in m['google']}, key=str)
    with ThreadPoolExecutor(16) as ex:
        res = dict(zip(flat, ex.map(st, flat)))
    for m in out:
        m['google'] = [res[a] for a in m['google']]

    mapa = dict(clientes=out, sem_google=sem_google, google_sem_acesso=g_sem_acesso,
                meta_sem_acesso=m_sem_acesso, meta_sem_conta=meta_sem_conta, meta_erro=meta_erro)
    json.dump(mapa, open(f'{ARQ}/mapa.json', 'w'), ensure_ascii=False)
    return dict(clientes=len(out), com_google=sum(1 for m in out if m['google']), com_meta=sum(1 for m in out if m['meta']),
                sem_google=len(sem_google), google_sem_acesso=len(g_sem_acesso), meta_sem_acesso=len(m_sem_acesso),
                meta_sem_conta=meta_sem_conta, meta_erro=meta_erro)
