# Etapa 4 - Coordenador: junta Google + Meta por cliente e gera o data.json do painel.
# Entrada: clientes.json, mapa.json, review_google.json, review_meta.json   Saída: /mnt/files/painel.json
import json, os, collections
from datetime import datetime, date
from zoneinfo import ZoneInfo

ARQ = '/mnt/files'


def _ler(nome, vazio):
    p = f'{ARQ}/{nome}'
    return json.load(open(p)) if os.path.exists(p) else vazio


def coordenar(fonte='ClickUp', grupo_rotulo='Grupo', fuso='America/Sao_Paulo'):
    A = {str(c['cliente']).strip(): str(c.get('grupo') or 'Sem grupo').strip() for c in json.load(open(f'{ARQ}/clientes.json'))}
    mapa = _ler('mapa.json', {})
    g = _ler('review_google.json', {'clients': [], 'skipped': [], 'no_access': [], 'not_running': [], 'window_7d': []})
    m = _ler('review_meta.json', {'clients': [], 'not_running': [], 'no_access': [], 'window_7d': []})
    G = {c['client']: c for c in g['clients'] if c['client'] in A}
    Mm = {c['client']: c for c in m['clients'] if c['client'] in A}
    O = {'critico': 0, 'atencao': 1, 'aviso': 2, 'ok': 3}
    rows = []
    for n in sorted(set(G) | set(Mm)):
        gc, mc = G.get(n), Mm.get(n)
        lv = min([x['level'] for x in (gc, mc) if x], key=lambda l: O[l])
        rows.append(dict(c=n, sq=A.get(n) or 'Sem grupo', lv=lv,
                         g=None if not gc else dict(lv=gc['level'], al=[i['text'] for i in gc['issues']], s7=round(gc['spend7'], 2), sm=round(gc['spendM'], 2),
                                                     saldo=gc['saldo'], pg=' / '.join(gc['pagamento']) or '—', on=gc['camp_on'], bad=gc['ads_bad']),
                         m=None if not mc else dict(lv=mc['level'], al=[i['text'] for i in mc['issues']], s7=mc['spend7'], s30=mc['spend30'], ld=mc['leads7'],
                                                     cpl=mc['cpl7'], saldo=mc['saldo'], pg=mc['pagamento'], on=mc['camp_on'])))
    rows.sort(key=lambda r: (O[r['lv']], r['c'].lower()))
    pul = [[x, 'Google: conta não encontrada pelo nome'] for x in g['skipped'] if x in A]
    pul += [[x[0] + ' (' + x[1] + ')', 'Google: ID informado sem acesso no conector'] for x in g.get('no_access', []) if x[0] in A]
    pul += [[x[0], 'Google: ' + ('contrata Google Ads, mas sem campanha/gasto em 30 dias' if x[1] else 'não roda Google Ads')] for x in g['not_running'] if x[0] in A]
    pul += [[x, 'Meta: sem campanha ativa nem gasto em 30 dias'] for x in m['not_running'] if x in A]
    pul += [[x, 'Meta: conta sem permissão de leitura no conector'] for x in m.get('no_access', []) if x in A]
    now = datetime.now(ZoneInfo(fuso))
    jan = g['window_7d'] or m['window_7d']
    janela = ' a '.join(date.fromisoformat(x).strftime('%d/%m') for x in jan) if jan else '—'
    out = dict(gerado=now.strftime('%d/%m/%Y %H:%M'), janela=janela, fonte=fonte, grupo_rotulo=grupo_rotulo,
               rows=rows, pul=pul, meta_sem_conta=mapa.get('meta_sem_conta', 0), meta_erro=mapa.get('meta_erro'))
    s = json.dumps(out, ensure_ascii=False, separators=(',', ':'))
    open(f'{ARQ}/painel.json', 'w').write(s)
    return dict(clientes=len(rows), niveis=dict(collections.Counter(r['lv'] for r in rows)),
                google=sum(1 for r in rows if r['g']), meta=sum(1 for r in rows if r['m']), bytes=len(s))
