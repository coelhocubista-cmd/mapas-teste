import csv
import json
import os
import time

import requests


ARQUIVO_ENTRADA_CSV = 'dados_cnpjs.csv'
ARQUIVO_SAIDA_JSON = 'startups_data.json'


def apenas_digitos(valor):
    return ''.join(filter(str.isdigit, str(valor or '')))


def normalizar_texto(valor):
    return str(valor or '').strip().upper()


def eh_curitiba_pr(dados):
    municipio = normalizar_texto(dados.get('municipio') or dados.get('cidade'))
    estado = normalizar_texto(dados.get('uf') or dados.get('estado'))
    endereco = normalizar_texto(dados.get('endereco') or dados.get('logradouro'))
    eh_curitiba = municipio == 'CURITIBA' or 'CURITIBA' in endereco
    eh_pr = not estado or estado in ('PR', 'PARANA', 'PARANÁ')
    return eh_curitiba and eh_pr


def consultar_cnpj(cnpj):
    """Consulta dados públicos do CNPJ via BrasilAPI."""
    cnpj_limpo = apenas_digitos(cnpj)
    url = f'https://brasilapi.com.br/api/cnpj/v1/{cnpj_limpo}'
    try:
        response = requests.get(url, timeout=15)
        if response.status_code == 200:
            return response.json()
        print(f'[!] CNPJ não encontrado na BrasilAPI ({cnpj}): HTTP {response.status_code}')
    except Exception as e:
        print(f'[-] Erro na API de CNPJ ({cnpj}): {e}')
    return None


def obter_coordenadas(logradouro, numero, bairro, municipio, estado):
    """Busca geolocalização via Nominatim (OpenStreetMap)."""
    endereco = f'{logradouro}, {numero}, {bairro}, {municipio}, {estado}, Brasil'
    url = 'https://nominatim.openstreetmap.org/search'
    headers = {'User-Agent': 'MapaStartupsPR_Bot/2.0 (contato@seusite.com)'}
    params = {'q': endereco, 'format': 'json', 'limit': 1}

    try:
        time.sleep(1.1)
        response = requests.get(url, headers=headers, params=params, timeout=15)
        if response.status_code == 200 and response.json():
            res = response.json()[0]
            return float(res['lat']), float(res['lon'])
    except Exception as e:
        print(f'[-] Erro na geolocalização: {e}')

    return None, None


def montar_startup(dados, cnpj, lat, lng):
    endereco = ', '.join(
        parte for parte in [
            dados.get('logradouro'),
            dados.get('numero'),
            dados.get('bairro'),
        ] if parte
    )
    return {
        'nome': dados.get('nome_fantasia') or dados.get('razao_social') or '',
        'razao_social': dados.get('razao_social') or '',
        'nome_fantasia': dados.get('nome_fantasia') or '',
        'cnpj': cnpj,
        'area_atuacao': dados.get('cnae_fiscal_descricao') or dados.get('cnae_fiscal') or '',
        'endereco': endereco,
        'municipio': dados.get('municipio') or '',
        'estado': dados.get('uf') or '',
        'data_fundacao': dados.get('data_inicio_atividade') or '',
        'situacao': dados.get('descricao_situacao_cadastral') or '',
        'capital': dados.get('capital_social') or 0,
        'lat': lat,
        'lng': lng,
        'contatos': {
            'email': dados.get('email') or '',
            'telefone': dados.get('ddd_telefone_1') or dados.get('telefone') or '',
        },
    }


def carregar_startups_existentes():
    if not os.path.exists(ARQUIVO_SAIDA_JSON):
        return []

    try:
        with open(ARQUIVO_SAIDA_JSON, 'r', encoding='utf-8') as f:
            dados = json.load(f)
    except Exception:
        print('[!] Arquivo JSON atual corrompido, iniciando do zero.')
        return []

    return [
        startup for startup in dados
        if eh_curitiba_pr(startup) and startup.get('lat') and startup.get('lng')
    ]


def processar():
    print('[*] Iniciando processamento...')

    novas_startups = carregar_startups_existentes()
    cnpjs_processados = {apenas_digitos(s.get('cnpj')) for s in novas_startups}

    if not os.path.exists(ARQUIVO_ENTRADA_CSV):
        print(f'[-] Erro: {ARQUIVO_ENTRADA_CSV} não encontrado.')
        return

    with open(ARQUIVO_ENTRADA_CSV, mode='r', encoding='utf-8') as f:
        content = f.read(1024)
        f.seek(0)
        dialect = csv.Sniffer().sniff(content)
        leitor = csv.DictReader(f, dialect=dialect)

        for linha in leitor:
            cnpj = linha.get('cnpj') or linha.get('CNPJ')
            if not cnpj or apenas_digitos(cnpj) in cnpjs_processados:
                continue

            print(f'[+] Processando novo CNPJ: {cnpj}')
            dados = consultar_cnpj(cnpj)
            if not dados:
                continue

            if not eh_curitiba_pr(dados):
                print(f'[i] Ignorando CNPJ fora de Curitiba/PR: {cnpj}')
                continue

            lat, lng = obter_coordenadas(
                dados.get('logradouro', ''),
                dados.get('numero', ''),
                dados.get('bairro', ''),
                dados.get('municipio', ''),
                dados.get('uf', ''),
            )

            if not lat or not lng:
                print(f'[i] Ignorando CNPJ sem geolocalização confiável: {cnpj}')
                continue

            novas_startups.append(montar_startup(dados, cnpj, lat, lng))
            cnpjs_processados.add(apenas_digitos(cnpj))

            if len(novas_startups) % 5 == 0:
                salvar(novas_startups)

    salvar(novas_startups)
    print(f'[*] Sucesso! Total de startups no mapa: {len(novas_startups)}')


def salvar(startups):
    with open(ARQUIVO_SAIDA_JSON, 'w', encoding='utf-8') as f_out:
        json.dump(startups, f_out, indent=4, ensure_ascii=False)


if __name__ == '__main__':
    processar()
