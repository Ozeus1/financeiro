from flask import Blueprint, render_template, request, jsonify
from flask_login import login_required, current_user
from models import db, Despesa, Receita, CategoriaDespesa, CategoriaReceita, Orcamento, MeioPagamento, FechamentoCartao, PrevisaoFinanceiraItem
from sqlalchemy import func, extract, desc
from datetime import datetime, timedelta, date
import calendar
import json
from dateutil.relativedelta import relativedelta

relatorios_bp = Blueprint('relatorios', __name__)

MESES_ABREV_PT = ['', 'Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun',
                  'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez']

MESES_PT = ['', 'Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho',
            'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro']


def formatar_mes_ano(d):
    """Formata uma data como 'Mes/Ano' usando abreviações em português."""
    return f'{MESES_ABREV_PT[d.month]}/{d.year}'


def formatar_mes_ano_extenso(mes, ano):
    """Formata mes/ano como 'Mes/Ano' usando nome completo em português."""
    return f'{MESES_PT[mes]}/{ano}'


def calcular_primeira_fatura(data_compra, dia_fechamento, dia_vencimento):
    """Retorna o primeiro mes de vencimento da fatura para uma compra."""
    if data_compra.day > dia_fechamento:
        meses_a_adicionar = 1 if dia_fechamento < dia_vencimento else 2
    else:
        meses_a_adicionar = 0 if dia_fechamento < dia_vencimento else 1

    return (data_compra + relativedelta(months=meses_a_adicionar)).replace(day=1)


@relatorios_bp.route('/balanco')
@login_required
def balanco():
    """Relatório de balanço mensal (receitas vs despesas) — últimos 12 meses"""
    hoje = datetime.now()
    data_inicio_12m = (hoje - relativedelta(months=11)).replace(day=1).date()
    ultimo_dia_mes = date(hoje.year, hoje.month, calendar.monthrange(hoje.year, hoje.month)[1])

    despesas_mensais = db.session.query(
        extract('year', Despesa.data_pagamento).label('ano'),
        extract('month', Despesa.data_pagamento).label('mes'),
        func.sum(Despesa.valor).label('total')
    ).join(Despesa.categoria).filter(
        func.lower(CategoriaDespesa.nome) != 'pagamentos',
        Despesa.user_id == current_user.id,
        Despesa.data_pagamento >= data_inicio_12m,
        Despesa.data_pagamento <= ultimo_dia_mes,
    ).group_by('ano', 'mes').order_by('ano', 'mes').all()

    receitas_mensais = db.session.query(
        extract('year', Receita.data_recebimento).label('ano'),
        extract('month', Receita.data_recebimento).label('mes'),
        func.sum(Receita.valor).label('total')
    ).filter(
        Receita.user_id == current_user.id,
        Receita.data_recebimento >= data_inicio_12m,
        Receita.data_recebimento <= ultimo_dia_mes,
    ).group_by('ano', 'mes').order_by('ano', 'mes').all()

    return render_template('relatorios/balanco.html',
                         despesas_mensais=despesas_mensais,
                         receitas_mensais=receitas_mensais)

@relatorios_bp.route('/despesas-mensal')
@login_required
def despesas_mensal():
    """Relatório mensal de despesas"""
    mes = request.args.get('mes', datetime.now().month, type=int)
    ano = request.args.get('ano', datetime.now().year, type=int)

    # Query por categoria - sempre filtrar por usuário
    despesas_por_categoria = db.session.query(
        CategoriaDespesa.id,
        CategoriaDespesa.nome,
        func.sum(Despesa.valor).label('total'),
        func.count(Despesa.id).label('quantidade')
    ).join(Despesa).filter(
        extract('month', Despesa.data_pagamento) == mes,
        extract('year', Despesa.data_pagamento) == ano,
        func.lower(CategoriaDespesa.nome) != 'pagamentos',
        Despesa.user_id == current_user.id
    ).group_by(CategoriaDespesa.id, CategoriaDespesa.nome).order_by(func.sum(Despesa.valor).desc()).all()

    total_mes = sum([d[2] for d in despesas_por_categoria])
    _meses_pt = ['Janeiro','Fevereiro','Março','Abril','Maio','Junho',
                 'Julho','Agosto','Setembro','Outubro','Novembro','Dezembro']
    nome_mes = _meses_pt[mes - 1]

    return render_template('relatorios/despesas_mensal.html',
                         despesas_por_categoria=despesas_por_categoria,
                         total_mes=total_mes,
                         mes=mes,
                         ano=ano,
                         nome_mes=nome_mes)

@relatorios_bp.route('/receitas-mensal')
@login_required
def receitas_mensal():
    """Relatório mensal de receitas"""
    mes = request.args.get('mes', datetime.now().month, type=int)
    ano = request.args.get('ano', datetime.now().year, type=int)

    from models import CategoriaReceita

    # Query por categoria - sempre filtrar por usuário
    receitas_por_categoria = db.session.query(
        CategoriaReceita.nome,
        func.sum(Receita.valor).label('total')
    ).join(Receita).filter(
        extract('month', Receita.data_recebimento) == mes,
        extract('year', Receita.data_recebimento) == ano,
        Receita.user_id == current_user.id
    ).group_by(CategoriaReceita.nome).order_by(func.sum(Receita.valor).desc()).all()

    total_mes = sum([r[1] for r in receitas_por_categoria])
    _meses_pt = ['Janeiro','Fevereiro','Março','Abril','Maio','Junho',
                 'Julho','Agosto','Setembro','Outubro','Novembro','Dezembro']
    nome_mes = _meses_pt[mes - 1]

    return render_template('relatorios/receitas_mensal.html',
                         receitas_por_categoria=receitas_por_categoria,
                         total_mes=total_mes,
                         mes=mes,
                         ano=ano,
                         nome_mes=nome_mes)

@relatorios_bp.route('/top-contas')
@login_required
def top_contas():
    """Top 10 contas de despesa"""
    mes = request.args.get('mes', datetime.now().month, type=int)
    ano = request.args.get('ano', datetime.now().year, type=int)

    # Query top 10 - sempre filtrar por usuário
    top_contas = db.session.query(
        CategoriaDespesa.nome,
        func.sum(Despesa.valor).label('total'),
        func.count(Despesa.id).label('quantidade')
    ).join(Despesa).filter(
        extract('month', Despesa.data_pagamento) == mes,
        extract('year', Despesa.data_pagamento) == ano,
        func.lower(CategoriaDespesa.nome) != 'pagamentos',
        Despesa.user_id == current_user.id
    ).group_by(CategoriaDespesa.nome).order_by(func.sum(Despesa.valor).desc()).limit(10).all()

    # Total do mês - sempre filtrar por usuário
    total_mes = db.session.query(func.sum(Despesa.valor)).join(Despesa.categoria).filter(
        extract('month', Despesa.data_pagamento) == mes,
        extract('year', Despesa.data_pagamento) == ano,
        func.lower(CategoriaDespesa.nome) != 'pagamentos',
        Despesa.user_id == current_user.id
    ).scalar() or 0

    _meses_pt = ['Janeiro','Fevereiro','Março','Abril','Maio','Junho',
                 'Julho','Agosto','Setembro','Outubro','Novembro','Dezembro']
    nome_mes = _meses_pt[mes - 1]

    return render_template('relatorios/top_contas.html',
                         top_contas=top_contas,
                         total_mes=total_mes,
                         mes=mes,
                         ano=ano,
                         nome_mes=nome_mes)

@relatorios_bp.route('/detalhes-despesas')
@login_required
def detalhes_despesas():
    """Detalhes de despesas filtradas por categoria, mês e ano"""
    categoria_nome = request.args.get('categoria')
    mes = request.args.get('mes', type=int)
    ano = request.args.get('ano', type=int)

    if not categoria_nome or not mes or not ano:
        return "Parâmetros inválidos", 400

    # Construir query para despesas filtradas - sempre filtrar por usuário
    despesas = Despesa.query.join(CategoriaDespesa).filter(
        CategoriaDespesa.nome == categoria_nome,
        extract('month', Despesa.data_pagamento) == mes,
        extract('year', Despesa.data_pagamento) == ano,
        Despesa.user_id == current_user.id
    ).order_by(Despesa.data_pagamento.desc()).all()

    # Calcular total
    total = sum(d.valor for d in despesas)

    _meses_pt = ['Janeiro','Fevereiro','Março','Abril','Maio','Junho',
                 'Julho','Agosto','Setembro','Outubro','Novembro','Dezembro']
    nome_mes = _meses_pt[mes - 1]

    return render_template('relatorios/detalhes_despesas.html',
                         despesas=despesas,
                         categoria_nome=categoria_nome,
                         mes=mes,
                         ano=ano,
                         total=total,
                         nome_mes=nome_mes)

@relatorios_bp.route('/orcado-vs-gasto')
@login_required
def orcado_vs_gasto():
    """Relatório de orçado vs gasto"""
    mes = request.args.get('mes', datetime.now().month, type=int)
    ano = request.args.get('ano', datetime.now().year, type=int)

    # Buscar orçamentos do usuário - sempre filtrar por usuário
    orcamentos = Orcamento.query.filter_by(user_id=current_user.id).all()

    # Para cada orçamento, calcular o gasto
    comparativo = []
    for orc in orcamentos:
        gasto = db.session.query(func.sum(Despesa.valor)).filter(
            Despesa.categoria_id == orc.categoria_id,
            extract('month', Despesa.data_pagamento) == mes,
            extract('year', Despesa.data_pagamento) == ano,
            Despesa.user_id == current_user.id
        ).scalar() or 0

        diferenca = orc.valor_orcado - gasto
        percentual = (gasto / orc.valor_orcado * 100) if orc.valor_orcado > 0 else 0

        comparativo.append({
            'categoria': orc.categoria.nome,
            'orcado': orc.valor_orcado,
            'gasto': gasto,
            'diferenca': diferenca,
            'percentual': percentual
        })

    _meses_pt = ['Janeiro','Fevereiro','Março','Abril','Maio','Junho',
                 'Julho','Agosto','Setembro','Outubro','Novembro','Dezembro']
    nome_mes = _meses_pt[mes - 1]

    return render_template('relatorios/orcado_vs_gasto.html',
                         comparativo=comparativo,
                         mes=mes,
                         ano=ano,
                         nome_mes=nome_mes)

@relatorios_bp.route('/previsao-cartoes')
@login_required
def previsao_cartoes():
    """Previsão de faturas de cartões de crédito (Histórico Completo)"""
    # Buscar todos os meios de pagamento do tipo cartão
    cartoes = MeioPagamento.query.filter_by(tipo='cartao', ativo=True, user_id=current_user.id).all()
    
    # Determinar intervalo de datas
    min_db_date = db.session.query(func.min(Despesa.data_pagamento)).scalar()
    max_db_date = db.session.query(func.max(Despesa.data_pagamento)).scalar()
    
    hoje = datetime.now().date()
    futuro_12m = hoje + relativedelta(months=12)
    
    # Definir início: menor data do banco ou hoje (se vazio)
    # Se a menor data for muito antiga (ex: > 2 anos), podemos limitar para não ficar gigante?
    # O usuário pediu "todos os meses", então vamos respeitar o histórico.
    start_date = min_db_date if min_db_date else hoje
    
    # Definir fim: maior data entre (banco, hoje + 12 meses, maior data de parcela)
    # Buscar despesas parceladas para calcular a data final real
    max_parcela_date = max_db_date
    
    # Query para buscar a maior data final de parcelamento - sempre filtrar por usuário
    despesas_parceladas = db.session.query(Despesa.data_pagamento, Despesa.num_parcelas).filter(
        Despesa.num_parcelas > 1,
        Despesa.user_id == current_user.id
    ).all()
    
    # Debug logging (print to console which shows in terminal)
    print(f"DEBUG: Found {len(despesas_parceladas)} parcel expenses for user {current_user.id}")
    
    for d_data, d_parcelas in despesas_parceladas:
        data_final = d_data + relativedelta(months=d_parcelas - 1)
        if not max_parcela_date or data_final > max_parcela_date:
            max_parcela_date = data_final
            
    # O final deve ser o maior entre:
    # 1. 12 meses a frente (mínimo garantido)
    # 2. Maior data de registro no banco
    # 3. Maior data de vencimento de parcela calculada
    
    candidates = [futuro_12m]
    if max_db_date:
        candidates.append(max_db_date)
    if max_parcela_date:
        candidates.append(max_parcela_date)
        
    end_date = max(candidates)
    
    print(f"DEBUG: End Date calculated: {end_date}")
    print(f"DEBUG: Max DB: {max_db_date}, Max Parcela: {max_parcela_date}, Futuro 12m: {futuro_12m}")
        
    # MODIFICADO: Definir intervalo fixo de visualização [-6 meses, +12 meses]
    start_date = (hoje - relativedelta(months=6)).replace(day=1)
    end_date_disp = (hoje + relativedelta(months=12)).replace(day=1)
    
    # Gerar lista de meses para EXIBIÇÃO
    meses_projecao = []
    curr_date = start_date
    while curr_date <= end_date_disp:
        meses_projecao.append(curr_date)
        curr_date += relativedelta(months=1)
            
    previsoes = []
    
    for cartao in cartoes:
        faturas = []
        total_restante = 0
        
        # Verificar configuração de fechamento
        config = FechamentoCartao.query.filter_by(meio_pagamento_id=cartao.id).first()
        dia_vencimento = config.dia_vencimento if config else 10
        dia_fechamento = config.dia_fechamento if config else 31 # Se não tem fechamento, considera fim do mês
        
        # Buscar TODAS as despesas deste cartão - sempre filtrar por usuário
        despesas = Despesa.query.filter_by(
            meio_pagamento_id=cartao.id,
            user_id=current_user.id
        ).all()
        
        # Dicionário para acumular totais por mês (ano, mes) -> valor
        totais_por_mes = {}
        
        for despesa in despesas:
            valor_parcela = despesa.valor / despesa.num_parcelas
            data_base = despesa.data_pagamento
            
            primeira_fatura = calcular_primeira_fatura(data_base, dia_fechamento, dia_vencimento)
                
            # Distribuir parcelas
            for i in range(despesa.num_parcelas):
                data_parcela = primeira_fatura + relativedelta(months=i)
                chave = (data_parcela.year, data_parcela.month)
                
                if chave not in totais_por_mes:
                    totais_por_mes[chave] = 0
                totais_por_mes[chave] += valor_parcela
        
        for data_ref in meses_projecao:
            mes = data_ref.month
            ano = data_ref.year
            
            # Pegar total calculado
            total = totais_por_mes.get((ano, mes), 0)
            
            # Estimar data exata de vencimento
            try:
                vencimento = date(ano, mes, dia_vencimento)
            except ValueError:
                ultimo_dia = calendar.monthrange(ano, mes)[1]
                vencimento = date(ano, mes, ultimo_dia)
            
            # Status e cálculo de restante
            is_futuro = False
            if date.today() > vencimento:
                status = 'Previsto'
                is_futuro = True
                # Nota: total_restante agora é calculado separadamente abaixo
            
            # Adicionar fatura à lista
            faturas.append({
                'mes_referencia': formatar_mes_ano(data_ref),
                'mes_int': mes,
                'ano_int': ano,
                'vencimento': vencimento,
                'total': total,
                'status': status,
                'is_futuro': is_futuro
            })

        # MODIFICADO: Calcular Total Restante REAL (soma de TUDO o que é futuro, mesmo fora da lista)
        total_restante = 0
        hoje_dt = date.today()
        # Verificar todas as chaves do dicionário
        for (ano_t, mes_t), valor_t in totais_por_mes.items():
             # Estimar vencimento simples (dia 10 ou config)
             # Não precisa ser exato, só saber se é futuro
             # Usar o último dia do mês se o dia de vencimento exceder (ex: dia 30 em Fev)
             last_day_of_month = calendar.monthrange(ano_t, mes_t)[1]
             effective_day = min(dia_vencimento, last_day_of_month)
             
             venc_t = date(ano_t, mes_t, effective_day)
             if venc_t >= hoje_dt:
                 total_restante += valor_t
            
        # Preparar dados para o gráfico (apenas o que está na tela)
        labels_grafico = [f['mes_referencia'] for f in faturas]
        dados_grafico = [f['total'] for f in faturas]

        # Adicionar cartão (se tiver faturas ou for ativo)
        previsoes.append({
            'cartao': cartao.nome,
            'cartao_id': cartao.id,
            'faturas': faturas,
            'total_restante': total_restante,
            'labels_grafico': labels_grafico,
            'dados_grafico': dados_grafico
        })
    
    # Gerar labels para o cabeçalho (não mais usado no layout vertical, mas mantido por compatibilidade se precisar)
    meses_labels = [formatar_mes_ano(d) for d in meses_projecao]
    
    # Calcular resumo global (soma de todas as faturas previstas de todos os cartões)
    resumo_global = {
        'total_geral': 0,
        'detalhes_mensais': []
    }
    
    # Agregar por mês através de todos os cartões
    totais_globais_por_mes = {}
    for previsao in previsoes:
        for fatura in previsao['faturas']:
            if fatura['status'] == 'Previsto':  # Apenas faturas futuras
                chave = (fatura['mes_int'], fatura['ano_int'])
                if chave not in totais_globais_por_mes:
                    totais_globais_por_mes[chave] = {
                        'mes_referencia': fatura['mes_referencia'],
                        'mes_int': fatura['mes_int'],
                        'ano_int': fatura['ano_int'],
                        'total': 0
                    }
                totais_globais_por_mes[chave]['total'] += fatura['total']
                resumo_global['total_geral'] += fatura['total']
    
    # Ordenar por ano/mês e converter para lista
    resumo_global['detalhes_mensais'] = sorted(
        totais_globais_por_mes.values(),
        key=lambda x: (x['ano_int'], x['mes_int'])
    )

    mes_atual = hoje.year * 12 + hoje.month
    meses_resumo = [
        item['ano_int'] * 12 + item['mes_int']
        for item in resumo_global['detalhes_mensais']
    ]
    periodo_padrao = [mes for mes in meses_resumo if mes_atual - 4 <= mes <= mes_atual + 11]
    periodo_resumo = periodo_padrao or meses_resumo or [mes_atual]

    # Passivo: soma do mês atual em diante (até o último registro disponível)
    resumo_global['passivo_total'] = sum(
        item['total'] for item in resumo_global['detalhes_mensais']
        if (item['ano_int'], item['mes_int']) >= (hoje.year, hoje.month)
    )
    resumo_global['passivo_inicio'] = formatar_mes_ano_extenso(hoje.month, hoje.year)
    if resumo_global['detalhes_mensais']:
        ultimo = resumo_global['detalhes_mensais'][-1]
        resumo_global['passivo_fim'] = formatar_mes_ano_extenso(ultimo['mes_int'], ultimo['ano_int'])
    else:
        resumo_global['passivo_fim'] = resumo_global['passivo_inicio']

    categorias = CategoriaDespesa.query.filter_by(ativo=True, user_id=current_user.id)\
                                       .order_by(CategoriaDespesa.nome).all()

    return render_template('relatorios/previsao_cartoes.html',
                         previsoes=previsoes,
                         meses_labels=meses_labels,
                         resumo_global=resumo_global,
                         mes_atual=mes_atual,
                         periodo_inicio=periodo_resumo[0],
                         periodo_fim=periodo_resumo[-1],
                         categorias=categorias)

@relatorios_bp.route('/api/fatura-detalhes/<int:cartao_id>/<int:mes>/<int:ano>')
@login_required
def api_fatura_detalhes(cartao_id, mes, ano):
    """API para retornar detalhes da fatura (transações)"""
    try:
        # Buscar TODAS as despesas deste cartão - sempre filtrar por usuário
        despesas = Despesa.query.filter_by(
            meio_pagamento_id=cartao_id,
            user_id=current_user.id
        ).order_by(Despesa.data_pagamento, Despesa.id).all()
        
        # Verificar configuração de fechamento para este cartão
        config = FechamentoCartao.query.filter_by(meio_pagamento_id=cartao_id).first()
        dia_fechamento = config.dia_fechamento if config else 31
        dia_vencimento = config.dia_vencimento if config else 10
        
        detalhes = []
        
        for d in despesas:
            valor_parcela = d.valor / d.num_parcelas
            data_base = d.data_pagamento
            
            primeira_fatura = calcular_primeira_fatura(data_base, dia_fechamento, dia_vencimento)
            # Verificar se alguma parcela cai no mês/ano solicitado
            for i in range(d.num_parcelas):
                data_parcela = primeira_fatura + relativedelta(months=i)
                
                if data_parcela.month == mes and data_parcela.year == ano:
                    # Encontrou! Adicionar aos detalhes
                    detalhes.append({
                        'id': d.id,
                        'data': d.data_pagamento.strftime('%d/%m/%Y'),
                        'descricao': d.descricao,
                        'valor': valor_parcela,
                        'categoria': d.categoria.nome,
                        'parcelas': f"{i+1}/{d.num_parcelas}" if d.num_parcelas > 1 else "À vista"
                    })
                    # Não precisa verificar outras parcelas desta despesa (uma por mês)
                    break
            
        # Ordenar por data de compra
        detalhes.sort(key=lambda x: datetime.strptime(x['data'], '%d/%m/%Y'))
            
        return jsonify(detalhes)
        
    except Exception as e:
        return jsonify({'error': str(e)}), 400

# APIs para gráficos
@relatorios_bp.route('/api/graficos/despesas-categoria')
@login_required
def api_despesas_categoria():
    """API JSON para gráfico de despesas por categoria"""
    mes = request.args.get('mes', datetime.now().month, type=int)
    ano = request.args.get('ano', datetime.now().year, type=int)

    # Query - sempre filtrar por usuário
    dados = db.session.query(
        CategoriaDespesa.nome,
        func.sum(Despesa.valor).label('total')
    ).join(Despesa).filter(
        extract('month', Despesa.data_pagamento) == mes,
        extract('year', Despesa.data_pagamento) == ano,
        func.lower(CategoriaDespesa.nome) != 'pagamentos',
        Despesa.user_id == current_user.id
    ).group_by(CategoriaDespesa.nome).all()

    return jsonify({
        'labels': [d[0] for d in dados],
        'values': [float(d[1]) for d in dados]
    })

@relatorios_bp.route('/api/graficos/balanco-mensal')
@login_required
def api_balanco_mensal():
    """API JSON para gráfico de balanço mensal (Últimos 12 meses)"""
    
    # Gerar lista dos últimos 12 meses (do atual para trás)
    hoje = datetime.now()
    meses_referencia = []
    for i in range(11, -1, -1):
        data = hoje - relativedelta(months=i)
        meses_referencia.append((data.year, data.month))
        
    # Inicializar estruturas de dados zeradas
    dados_alinhados = {
        'labels': [],
        'receitas': [],
        'despesas': [],
        'saldos': []
    }
    
    for ano, mes in meses_referencia:
        # Format label
        label = f"{mes:02d}/{ano}"
        dados_alinhados['labels'].append(label)
        
        # Buscar Receita deste mês
        receita = db.session.query(func.sum(Receita.valor)).filter(
            extract('month', Receita.data_recebimento) == mes,
            extract('year', Receita.data_recebimento) == ano,
            Receita.user_id == current_user.id
        ).scalar() or 0.0
        
        # Buscar Despesa deste mês (exceto 'Pagamentos')
        despesa = db.session.query(func.sum(Despesa.valor)).join(CategoriaDespesa).filter(
            func.lower(CategoriaDespesa.nome) != 'pagamentos',
            extract('month', Despesa.data_pagamento) == mes,
            extract('year', Despesa.data_pagamento) == ano,
            Despesa.user_id == current_user.id
        ).scalar() or 0.0
        
        # Calcular Saldo
        saldo = receita - despesa
        
        dados_alinhados['receitas'].append(float(receita))
        dados_alinhados['despesas'].append(float(despesa))
        dados_alinhados['saldos'].append(float(saldo))

    return jsonify(dados_alinhados)

@relatorios_bp.route('/despesas_por_categoria_evolucao')
@login_required
def despesas_por_categoria_evolucao():
    # Get filter parameters
    categoria_id = request.args.get('categoria_id')
    mes_inicio = request.args.get('mes_inicio')
    mes_fim = request.args.get('mes_fim')

    # Padrão: últimos 12 meses (até o mês atual)
    if not mes_inicio and not mes_fim:
        hoje = date.today()
        mes_fim = hoje.strftime('%Y-%m')
        mes_inicio = (hoje - relativedelta(months=11)).strftime('%Y-%m')

    # Base query - sempre filtrar por usuário
    query = db.session.query(
        func.to_char(Despesa.data_pagamento, 'YYYY-MM').label('mes_ano'),
        func.sum(Despesa.valor).label('total'),
        func.count(Despesa.id).label('quantidade')
    ).join(CategoriaDespesa).filter(
        Despesa.user_id == current_user.id
    )

    # Apply filters
    if categoria_id:
        query = query.filter(Despesa.categoria_id == categoria_id)

    if mes_inicio:
        query = query.filter(func.to_char(Despesa.data_pagamento, 'YYYY-MM') >= mes_inicio)

    if mes_fim:
        query = query.filter(func.to_char(Despesa.data_pagamento, 'YYYY-MM') <= mes_fim)

    # Group and order
    query = query.group_by('mes_ano').order_by(desc('mes_ano'))

    resultados = query.all()

    # Get all categories for the filter dropdown
    categorias = CategoriaDespesa.query.filter_by(user_id=current_user.id).order_by(CategoriaDespesa.nome).all()
    
    # Prepare data for chart
    chart_labels = []
    chart_data = []
    
    # Process results for display and chart (reverse for chronological chart)
    resultados_processados = []
    for r in reversed(resultados):
        mes_ano_obj = datetime.strptime(r.mes_ano, '%Y-%m')
        mes_ano_fmt = mes_ano_obj.strftime('%m/%Y')
        chart_labels.append(mes_ano_fmt)
        chart_data.append(float(r.total))
        
        # Calculate start and end date for the month
        import calendar
        ultimo_dia = calendar.monthrange(mes_ano_obj.year, mes_ano_obj.month)[1]
        data_inicio_mes = date(mes_ano_obj.year, mes_ano_obj.month, 1).strftime('%Y-%m-%d')
        data_fim_mes = date(mes_ano_obj.year, mes_ano_obj.month, ultimo_dia).strftime('%Y-%m-%d')
        
        resultados_processados.append({
            'mes_ano': r.mes_ano,
            'total': r.total,
            'quantidade': r.quantidade,
            'data_inicio': data_inicio_mes,
            'data_fim': data_fim_mes
        })

    # Reverse back to show most recent first in table
    resultados_processados.reverse()

    return render_template(
        'relatorios/despesas_por_categoria_evolucao.html',
        resultados=resultados_processados,
        categorias=categorias,

        categoria_selecionada=int(categoria_id) if categoria_id else None,
        mes_inicio=mes_inicio,
        mes_fim=mes_fim,
        chart_labels=chart_labels,
        chart_data=chart_data
    )

@relatorios_bp.route('/despesas_por_pagamento')
@login_required
def despesas_por_pagamento():
    # Get filter parameters
    meio_pagamento = request.args.get('meio_pagamento')

    # Base query - sempre filtrar por usuário
    query = db.session.query(
        func.to_char(Despesa.data_pagamento, 'YYYY-MM').label('mes_ano'),
        func.sum(Despesa.valor).label('total'),
        func.count(Despesa.id).label('quantidade')
    ).join(MeioPagamento).filter(
        Despesa.user_id == current_user.id
    )

    # Apply filters
    if meio_pagamento:
        query = query.filter(MeioPagamento.nome == meio_pagamento)

    # Group and order
    query = query.group_by('mes_ano').order_by(desc('mes_ano'))

    resultados = query.all()

    # Get all payment methods for the filter dropdown
    meios_pagamento = [m.nome for m in MeioPagamento.query.filter_by(user_id=current_user.id).order_by(MeioPagamento.nome).all()]
    
    # Prepare data for chart
    chart_labels = []
    chart_data = []
    
    # Get payment method ID if selected
    meio_pagamento_id = None
    if meio_pagamento:
        mp = MeioPagamento.query.filter_by(nome=meio_pagamento, user_id=current_user.id).first()
        if mp:
            meio_pagamento_id = mp.id

    # Process results for display and chart (reverse for chronological chart)
    resultados_processados = []
    for r in reversed(resultados):
        mes_ano_obj = datetime.strptime(r.mes_ano, '%Y-%m')
        mes_ano_fmt = mes_ano_obj.strftime('%m/%Y')
        chart_labels.append(mes_ano_fmt)
        chart_data.append(float(r.total))
        
        # Calculate start and end date for the month
        import calendar
        ultimo_dia = calendar.monthrange(mes_ano_obj.year, mes_ano_obj.month)[1]
        data_inicio_mes = date(mes_ano_obj.year, mes_ano_obj.month, 1).strftime('%Y-%m-%d')
        data_fim_mes = date(mes_ano_obj.year, mes_ano_obj.month, ultimo_dia).strftime('%Y-%m-%d')
        
        resultados_processados.append({
            'mes_ano': r.mes_ano,
            'total': r.total,
            'quantidade': r.quantidade,
            'data_inicio': data_inicio_mes,
            'data_fim': data_fim_mes
        })
        
    # Reverse back to show most recent first in table
    resultados_processados.reverse()

    return render_template(
        'relatorios/despesas_por_pagamento.html',
        resultados=resultados_processados,
        meios_pagamento=meios_pagamento,
        meio_selecionado=meio_pagamento,
        meio_pagamento_id=meio_pagamento_id,
        chart_labels=chart_labels,
        chart_data=chart_data
    )

@relatorios_bp.route('/despesas_entre_datas')
@login_required
def despesas_entre_datas():
    # Get filter parameters
    data_inicio = request.args.get('data_inicio')
    data_fim = request.args.get('data_fim')
    
    resultados = []
    total_geral = 0
    chart_labels = []
    chart_data = []
    
    if data_inicio and data_fim:
        # Query - filtrar por usuário
        query = db.session.query(
            CategoriaDespesa.id.label('categoria_id'),
            CategoriaDespesa.nome.label('categoria'),
            func.sum(Despesa.valor).label('total'),
            func.count(Despesa.id).label('quantidade')
        ).join(CategoriaDespesa).filter(
            Despesa.data_pagamento.between(data_inicio, data_fim),
            func.lower(CategoriaDespesa.nome) != 'pagamentos',
            Despesa.user_id == current_user.id
        )

        # Group and order
        query = query.group_by(CategoriaDespesa.id, CategoriaDespesa.nome).order_by(desc('total'))

        resultados = query.all()

        # Calculate total
        total_geral = sum(r.total for r in resultados)
        
        # Prepare data for chart
        for r in resultados:
            chart_labels.append(r.categoria)
            chart_data.append(float(r.total))
            
    return render_template(
        'relatorios/despesas_entre_datas.html',
        resultados=resultados,
        data_inicio=data_inicio,
        data_fim=data_fim,
        total_geral=total_geral,
        chart_labels=chart_labels,
        chart_data=chart_data
    )

@relatorios_bp.route('/despesas_mensais_periodo')
@login_required
def despesas_mensais_periodo():
    # Get filter parameters
    data_inicio = request.args.get('data_inicio')
    data_fim = request.args.get('data_fim')
    
    resultados = []
    total_geral = 0
    chart_labels = []
    chart_data = []
    
    if data_inicio and data_fim:
        # Query - filtrar por usuário
        query = db.session.query(
            func.to_char(Despesa.data_pagamento, 'YYYY-MM').label('mes_ano'),
            func.sum(Despesa.valor).label('total'),
            func.count(Despesa.id).label('quantidade')
        ).join(Despesa.categoria).filter(
            Despesa.data_pagamento.between(data_inicio, data_fim),
            func.lower(CategoriaDespesa.nome) != 'pagamentos',
            Despesa.user_id == current_user.id
        )

        # Group and order
        query = query.group_by('mes_ano').order_by('mes_ano')
        
        resultados = query.all()
        
        # Calculate total
        total_geral = sum(r.total for r in resultados)
        
        # Prepare data for chart
        resultados_processados = []
        for r in resultados:
            mes_ano_obj = datetime.strptime(r.mes_ano, '%Y-%m')
            mes_ano_fmt = mes_ano_obj.strftime('%m/%Y')
            chart_labels.append(mes_ano_fmt)
            chart_data.append(float(r.total))
            
            # Calculate start and end date for the month
            import calendar
            ultimo_dia = calendar.monthrange(mes_ano_obj.year, mes_ano_obj.month)[1]
            data_inicio_mes = date(mes_ano_obj.year, mes_ano_obj.month, 1).strftime('%Y-%m-%d')
            data_fim_mes = date(mes_ano_obj.year, mes_ano_obj.month, ultimo_dia).strftime('%Y-%m-%d')
            
            resultados_processados.append({
                'mes_ano': r.mes_ano,
                'total': r.total,
                'quantidade': r.quantidade,
                'data_inicio': data_inicio_mes,
                'data_fim': data_fim_mes
            })
        resultados = resultados_processados
            
    return render_template(
        'relatorios/despesas_mensais_periodo.html',
        resultados=resultados,
        data_inicio=data_inicio,
        data_fim=data_fim,
        total_geral=total_geral,
        chart_labels=chart_labels,
        chart_data=chart_data
    )

@relatorios_bp.route('/top-10-despesas')
@login_required
def top_10_despesas():
    """Top 10 Maiores Despesas"""
    # Filtros de período
    periodo = request.args.get('periodo', 'mes_atual')
    data_inicio = request.args.get('data_inicio')
    data_fim = request.args.get('data_fim')

    # Determinar datas baseado no período
    hoje = datetime.now()
    if periodo == 'mes_atual':
        data_inicio = date(hoje.year, hoje.month, 1)
        ultimo_dia = calendar.monthrange(hoje.year, hoje.month)[1]
        data_fim = date(hoje.year, hoje.month, ultimo_dia)
    elif periodo == 'ultimos_3_meses':
        data_fim = date(hoje.year, hoje.month, calendar.monthrange(hoje.year, hoje.month)[1])
        data_inicio = (data_fim - timedelta(days=90))
    elif periodo == 'ultimos_6_meses':
        data_fim = date(hoje.year, hoje.month, calendar.monthrange(hoje.year, hoje.month)[1])
        data_inicio = (data_fim - timedelta(days=180))
    elif periodo == 'ultimo_ano':
        data_fim = date(hoje.year, hoje.month, calendar.monthrange(hoje.year, hoje.month)[1])
        data_inicio = (data_fim - timedelta(days=365))
    elif periodo == 'personalizado' and data_inicio and data_fim:
        data_inicio = datetime.strptime(data_inicio, '%Y-%m-%d').date()
        data_fim = datetime.strptime(data_fim, '%Y-%m-%d').date()
    else:
        # Padrão: mês atual
        data_inicio = date(hoje.year, hoje.month, 1)
        ultimo_dia = calendar.monthrange(hoje.year, hoje.month)[1]
        data_fim = date(hoje.year, hoje.month, ultimo_dia)

    # Buscar top 10 despesas
    top_despesas = Despesa.query.join(Despesa.categoria).filter(
        Despesa.user_id == current_user.id,
        Despesa.data_pagamento >= data_inicio,
        Despesa.data_pagamento <= data_fim,
        func.lower(CategoriaDespesa.nome) != 'pagamentos',
    ).order_by(Despesa.valor.desc()).limit(10).all()

    # Calcular estatísticas
    total_top10 = sum([d.valor for d in top_despesas])

    total_periodo = db.session.query(func.sum(Despesa.valor)).join(Despesa.categoria).filter(
        Despesa.user_id == current_user.id,
        Despesa.data_pagamento >= data_inicio,
        Despesa.data_pagamento <= data_fim,
        func.lower(CategoriaDespesa.nome) != 'pagamentos',
    ).scalar() or 0

    quantidade_total = db.session.query(func.count(Despesa.id)).join(Despesa.categoria).filter(
        Despesa.user_id == current_user.id,
        Despesa.data_pagamento >= data_inicio,
        Despesa.data_pagamento <= data_fim,
        func.lower(CategoriaDespesa.nome) != 'pagamentos',
    ).scalar() or 0

    media_despesa = total_periodo / quantidade_total if quantidade_total > 0 else 0

    # Dados para o gráfico
    chart_labels = [f"{d.descricao[:30]}..." if len(d.descricao) > 30 else d.descricao for d in top_despesas]
    chart_data = [float(d.valor) for d in top_despesas]

    return render_template(
        'relatorios/top_10_despesas.html',
        top_despesas=top_despesas,
        periodo=periodo,
        data_inicio=data_inicio,
        data_fim=data_fim,
        total_top10=total_top10,
        total_periodo=total_periodo,
        quantidade_total=quantidade_total,
        media_despesa=media_despesa,
        chart_labels=chart_labels,
        chart_data=chart_data
    )

@relatorios_bp.route('/evolucao-temporal')
@login_required
def evolucao_temporal():
    """Evolução Temporal dos Gastos (Diários)"""
    # Filtros de período
    periodo = request.args.get('periodo', 'mes_atual')
    data_inicio = request.args.get('data_inicio')
    data_fim = request.args.get('data_fim')

    # Determinar datas baseado no período
    hoje = datetime.now()
    if periodo == 'mes_atual':
        data_inicio = date(hoje.year, hoje.month, 1)
        ultimo_dia = calendar.monthrange(hoje.year, hoje.month)[1]
        data_fim = date(hoje.year, hoje.month, ultimo_dia)
    elif periodo == 'ultimos_3_meses':
        data_fim = date(hoje.year, hoje.month, calendar.monthrange(hoje.year, hoje.month)[1])
        data_inicio = (data_fim - timedelta(days=90))
    elif periodo == 'ultimos_6_meses':
        data_fim = date(hoje.year, hoje.month, calendar.monthrange(hoje.year, hoje.month)[1])
        data_inicio = (data_fim - timedelta(days=180))
    elif periodo == 'ultimo_ano':
        data_fim = date(hoje.year, hoje.month, calendar.monthrange(hoje.year, hoje.month)[1])
        data_inicio = (data_fim - timedelta(days=365))
    elif periodo == 'personalizado' and data_inicio and data_fim:
        data_inicio = datetime.strptime(data_inicio, '%Y-%m-%d').date()
        data_fim = datetime.strptime(data_fim, '%Y-%m-%d').date()
    else:
        # Padrão: mês atual
        data_inicio = date(hoje.year, hoje.month, 1)
        ultimo_dia = calendar.monthrange(hoje.year, hoje.month)[1]
        data_fim = date(hoje.year, hoje.month, ultimo_dia)

    # Buscar despesas agrupadas por dia
    gastos_diarios = db.session.query(
        Despesa.data_pagamento,
        func.sum(Despesa.valor).label('total')
    ).join(Despesa.categoria).filter(
        Despesa.user_id == current_user.id,
        Despesa.data_pagamento >= data_inicio,
        Despesa.data_pagamento <= data_fim,
        func.lower(CategoriaDespesa.nome) != 'pagamentos',
    ).group_by(Despesa.data_pagamento).order_by(Despesa.data_pagamento).all()

    # Criar série temporal completa (incluindo dias sem gastos)
    delta = data_fim - data_inicio
    todos_dias = {}
    for i in range(delta.days + 1):
        dia = data_inicio + timedelta(days=i)
        todos_dias[dia] = 0.0

    # Preencher com gastos reais
    for gasto in gastos_diarios:
        todos_dias[gasto.data_pagamento] = float(gasto.total)

    # Preparar dados para o gráfico
    chart_labels = [dia.strftime('%d/%m') for dia in sorted(todos_dias.keys())]
    chart_data = [todos_dias[dia] for dia in sorted(todos_dias.keys())]

    # Estatísticas
    total_periodo = sum(chart_data)
    dias_com_gastos = len([v for v in chart_data if v > 0])
    media_diaria = total_periodo / len(chart_data) if len(chart_data) > 0 else 0
    maior_gasto_dia = max(chart_data) if chart_data else 0

    return render_template(
        'relatorios/evolucao_temporal.html',
        periodo=periodo,
        data_inicio=data_inicio,
        data_fim=data_fim,
        total_periodo=total_periodo,
        dias_com_gastos=dias_com_gastos,
        media_diaria=media_diaria,
        maior_gasto_dia=maior_gasto_dia,
        chart_labels=chart_labels,
        chart_data=chart_data
    )

@relatorios_bp.route('/comparativo-anual')
@login_required
def comparativo_anual():
    """Comparativo de Gastos Mensais por Ano"""
    # Buscar todos os anos disponíveis para o usuário
    anos_disponiveis = db.session.query(
        extract('year', Despesa.data_pagamento).label('ano')
    ).filter(
        Despesa.user_id == current_user.id
    ).distinct().order_by('ano').all()

    anos = [int(a.ano) for a in anos_disponiveis]

    # Se não há anos, mostrar vazio
    if not anos:
        return render_template(
            'relatorios/comparativo_anual.html',
            anos=[],
            meses_pt=['Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun', 'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez'],
            chart_labels=[],
            datasets=[]
        )

    # Buscar gastos mensais por ano
    gastos = db.session.query(
        extract('year', Despesa.data_pagamento).label('ano'),
        extract('month', Despesa.data_pagamento).label('mes'),
        func.sum(Despesa.valor).label('total')
    ).join(Despesa.categoria).filter(
        Despesa.user_id == current_user.id,
        func.lower(CategoriaDespesa.nome) != 'pagamentos',
    ).group_by('ano', 'mes').order_by('ano', 'mes').all()

    # Organizar dados por ano e mês
    dados_por_ano = {}
    for ano in anos:
        dados_por_ano[ano] = {m: 0.0 for m in range(1, 13)}

    for gasto in gastos:
        ano = int(gasto.ano)
        mes = int(gasto.mes)
        dados_por_ano[ano][mes] = float(gasto.total)

    # Preparar datasets para Chart.js
    meses_pt = ['Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun', 'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez']
    cores = [
        '#3498db', '#e74c3c', '#2ecc71', '#f39c12', '#9b59b6',
        '#1abc9c', '#34495e', '#e67e22', '#95a5a6', '#d35400'
    ]

    datasets = []
    for idx, ano in enumerate(anos):
        datasets.append({
            'label': str(ano),
            'data': [dados_por_ano[ano][m] for m in range(1, 13)],
            'backgroundColor': cores[idx % len(cores)],
            'borderColor': cores[idx % len(cores)],
            'borderWidth': 2
        })

    return render_template(
        'relatorios/comparativo_anual.html',
        anos=anos,
        meses_pt=meses_pt,
        chart_labels=meses_pt,
        datasets=datasets
    )



@relatorios_bp.route('/previsao-financeira')
@login_required
def previsao_financeira():
    """Relatório de Previsão Financeira mensal."""
    from dateutil.relativedelta import relativedelta as _rd

    hoje = date.today()
    horizonte = request.args.get('horizonte', 'proximo_ano')
    num_meses = (12 - hoje.month + 1) if horizonte == 'resto_ano' else (12 - hoje.month + 1) + 12

    meses_proj = []
    for i in range(num_meses):
        d = hoje.replace(day=1) + _rd(months=i)
        meses_proj.append({'mes': d.month, 'ano': d.year,
                           'label': d.strftime('%b/%Y'),
                           'key': f"{d.year}-{d.month:02d}"})

    # faturas de cartao por mes
    cartoes = MeioPagamento.query.filter_by(tipo='cartao', ativo=True, user_id=current_user.id).all()
    fech_map = {fc.meio_pagamento_id: fc for fc in FechamentoCartao.query.filter(
        FechamentoCartao.meio_pagamento_id.in_([c.id for c in cartoes])).all()}
    faturas_por_mes = {m['key']: 0.0 for m in meses_proj}

    for cartao in cartoes:
        fc = fech_map.get(cartao.id)
        dia_f = fc.dia_fechamento if fc else 1
        dia_v = fc.dia_vencimento if fc else 10
        for desp in Despesa.query.filter_by(user_id=current_user.id, meio_pagamento_id=cartao.id).all():
            if not desp.data_pagamento:
                continue
            n = desp.num_parcelas or 1
            vp = round(desp.valor / n, 2)
            for p in range(n):
                mes_fat = calcular_primeira_fatura(desp.data_pagamento + _rd(months=p), dia_f, dia_v)
                key = f"{mes_fat.year}-{mes_fat.month:02d}"
                if key in faturas_por_mes:
                    faturas_por_mes[key] += vp

    meses_data = [{'mes': m['mes'], 'ano': m['ano'], 'label': m['label'], 'key': m['key'],
                   'fatura_cartao': round(faturas_por_mes[m['key']], 2)} for m in meses_proj]

    # Itens de receita/despesa fixa salvos previamente pelo usuário
    itens_salvos = PrevisaoFinanceiraItem.query.filter_by(user_id=current_user.id).all()
    receitas_salvas = []
    despesas_salvas = []
    for item in itens_salvos:
        item_dict = {
            'nome': item.nome,
            'valor': item.valor,
            'tipo': item.recorrencia_tipo,
            'meses': json.loads(item.meses_json) if item.meses_json else [],
            'inicio': item.periodo_inicio,
            'fim': item.periodo_fim,
            'overrides': json.loads(item.overrides_json) if item.overrides_json else {},
        }
        if item.tipo == 'receita':
            receitas_salvas.append(item_dict)
        else:
            despesas_salvas.append(item_dict)

    return render_template('relatorios/previsao_financeira.html',
                           meses_data=meses_data, horizonte=horizonte,
                           receitas_salvas=receitas_salvas, despesas_salvas=despesas_salvas)


@relatorios_bp.route('/api/previsao-financeira/calcular', methods=['POST'])
@login_required
def api_previsao_financeira_calcular():
    """Calcula previsão com receitas e despesas fixas informadas pelo usuário."""
    from dateutil.relativedelta import relativedelta as _rd

    payload = request.get_json(force=True) or {}
    horizonte = payload.get('horizonte', 'proximo_ano')
    receitas_input = payload.get('receitas', [])
    despesas_input = payload.get('despesas', [])

    hoje = date.today()
    num_meses = (12 - hoje.month + 1) if horizonte == 'resto_ano' else (12 - hoje.month + 1) + 12

    meses_proj = []
    for i in range(num_meses):
        d = hoje.replace(day=1) + _rd(months=i)
        meses_proj.append({'mes': d.month, 'ano': d.year,
                           'label': d.strftime('%b/%Y'),
                           'key': f"{d.year}-{d.month:02d}"})

    # faturas cartao
    cartoes = MeioPagamento.query.filter_by(tipo='cartao', ativo=True, user_id=current_user.id).all()
    fech_map = {fc.meio_pagamento_id: fc for fc in FechamentoCartao.query.filter(
        FechamentoCartao.meio_pagamento_id.in_([c.id for c in cartoes])).all()}
    faturas_por_mes = {m['key']: 0.0 for m in meses_proj}

    for cartao in cartoes:
        fc = fech_map.get(cartao.id)
        dia_f = fc.dia_fechamento if fc else 1
        dia_v = fc.dia_vencimento if fc else 10
        for desp in Despesa.query.filter_by(user_id=current_user.id, meio_pagamento_id=cartao.id).all():
            if not desp.data_pagamento:
                continue
            n = desp.num_parcelas or 1
            vp = round(desp.valor / n, 2)
            for p in range(n):
                mes_fat = calcular_primeira_fatura(desp.data_pagamento + _rd(months=p), dia_f, dia_v)
                key = f"{mes_fat.year}-{mes_fat.month:02d}"
                if key in faturas_por_mes:
                    faturas_por_mes[key] += vp

    def _keys_ativos(item):
        tipo = item.get('tipo', 'todos')
        if tipo == 'meses_especificos':
            sel = set(int(x) for x in item.get('meses', []))
            return {m['key'] for m in meses_proj if m['mes'] in sel}
        if tipo == 'periodo':
            try:
                ini = datetime.strptime(item.get('inicio', ''), '%Y-%m').date()
                fim = datetime.strptime(item.get('fim', ''), '%Y-%m').date()
                return {m['key'] for m in meses_proj
                        if ini <= date(m['ano'], m['mes'], 1) <= fim}
            except Exception:
                pass
        return {m['key'] for m in meses_proj}

    resultado = []
    for m in meses_proj:
        key = m['key']
        fatura = round(faturas_por_mes[key], 2)

        rec_det = []
        for r in receitas_input:
            if key in _keys_ativos(r):
                ov = r.get('overrides', {})
                val = float(ov.get(key, r.get('valor', 0)))
                if val > 0:
                    rec_det.append({'nome': r.get('nome', 'Receita'), 'valor': round(val, 2)})

        desp_det = []
        for d in despesas_input:
            if key in _keys_ativos(d):
                ov = d.get('overrides', {})
                val = float(ov.get(key, d.get('valor', 0)))
                if val > 0:
                    desp_det.append({'nome': d.get('nome', 'Despesa'), 'valor': round(val, 2)})

        total_rec = sum(r['valor'] for r in rec_det)
        total_desp = sum(d['valor'] for d in desp_det)
        total_saidas = round(fatura + total_desp, 2)

        resultado.append({
            'key': key, 'label': m['label'], 'mes': m['mes'], 'ano': m['ano'],
            'receitas': rec_det, 'total_receitas': round(total_rec, 2),
            'fatura_cartao': fatura,
            'despesas_fixas': desp_det, 'total_despesas_fixas': round(total_desp, 2),
            'total_saidas': total_saidas,
            'saldo': round(total_rec - total_saidas, 2),
        })

    return jsonify({'success': True, 'meses': resultado})


@relatorios_bp.route('/api/previsao-financeira/itens', methods=['POST'])
@login_required
def api_previsao_financeira_salvar_itens():
    """Salva (substituindo) as receitas e despesas fixas do usuário."""
    payload = request.get_json(force=True) or {}
    receitas_input = payload.get('receitas', [])
    despesas_input = payload.get('despesas', [])

    try:
        PrevisaoFinanceiraItem.query.filter_by(user_id=current_user.id).delete()

        for tipo, itens in (('receita', receitas_input), ('despesa', despesas_input)):
            for it in itens:
                novo = PrevisaoFinanceiraItem(
                    tipo=tipo,
                    nome=(it.get('nome') or ('Receita' if tipo == 'receita' else 'Despesa'))[:120],
                    valor=float(it.get('valor', 0) or 0),
                    recorrencia_tipo=it.get('tipo', 'todos'),
                    meses_json=json.dumps(it.get('meses', [])),
                    periodo_inicio=it.get('inicio') or None,
                    periodo_fim=it.get('fim') or None,
                    overrides_json=json.dumps(it.get('overrides', {})),
                    user_id=current_user.id,
                )
                db.session.add(novo)

        db.session.commit()
        return jsonify({'success': True})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 400


@relatorios_bp.route('/extrato-financeiro')
@login_required
def extrato_financeiro():
    """Extrato financeiro do mês: receitas x despesas por categoria, em gráficos de pizza."""
    mes = request.args.get('mes', datetime.now().month, type=int)
    ano = request.args.get('ano', datetime.now().year, type=int)

    # Receitas por categoria
    receitas_query = db.session.query(
        CategoriaReceita.nome,
        func.sum(Receita.valor).label('total')
    ).join(Receita).filter(
        extract('month', Receita.data_recebimento) == mes,
        extract('year', Receita.data_recebimento) == ano,
        Receita.user_id == current_user.id
    ).group_by(CategoriaReceita.nome).order_by(func.sum(Receita.valor).desc()).all()

    # Despesas por categoria
    despesas_query = db.session.query(
        CategoriaDespesa.nome,
        func.sum(Despesa.valor).label('total')
    ).join(Despesa).filter(
        extract('month', Despesa.data_pagamento) == mes,
        extract('year', Despesa.data_pagamento) == ano,
        func.lower(CategoriaDespesa.nome) != 'pagamentos',
        Despesa.user_id == current_user.id
    ).group_by(CategoriaDespesa.nome).order_by(func.sum(Despesa.valor).desc()).all()

    def _agrupar(itens, limite):
        principais = itens[:limite]
        resto = itens[limite:]
        resultado = [{'nome': nome, 'valor': round(total, 2), 'categorias': [nome]} for nome, total in principais]
        if resto:
            outros = round(sum(total for _, total in resto), 2)
            if outros > 0:
                resultado.append({'nome': 'Outros', 'valor': outros, 'categorias': [nome for nome, _ in resto]})
        return resultado

    receitas_grupo = _agrupar(receitas_query, 5)
    despesas_grupo = _agrupar(despesas_query, 10)

    total_receitas = round(sum(r['valor'] for r in receitas_grupo), 2)
    total_despesas = round(sum(d['valor'] for d in despesas_grupo), 2)

    _meses_pt = ['Janeiro','Fevereiro','Março','Abril','Maio','Junho',
                 'Julho','Agosto','Setembro','Outubro','Novembro','Dezembro']
    nome_mes = _meses_pt[mes - 1]

    return render_template('relatorios/extrato_financeiro.html',
                           receitas_grupo=receitas_grupo,
                           despesas_grupo=despesas_grupo,
                           total_receitas=total_receitas,
                           total_despesas=total_despesas,
                           mes=mes, ano=ano, nome_mes=nome_mes)


@relatorios_bp.route('/api/extrato-financeiro/itens')
@login_required
def api_extrato_financeiro_itens():
    """Retorna os lançamentos (despesas ou receitas) das categorias informadas, no mês/ano."""
    tipo = request.args.get('tipo')  # 'receita' ou 'despesa'
    mes = request.args.get('mes', type=int)
    ano = request.args.get('ano', type=int)
    categorias = request.args.getlist('categoria')

    if tipo not in ('receita', 'despesa') or not mes or not ano or not categorias:
        return jsonify({'success': False, 'error': 'Parâmetros inválidos'}), 400

    if tipo == 'despesa':
        registros = Despesa.query.join(CategoriaDespesa).filter(
            CategoriaDespesa.nome.in_(categorias),
            extract('month', Despesa.data_pagamento) == mes,
            extract('year', Despesa.data_pagamento) == ano,
            Despesa.user_id == current_user.id
        ).order_by(Despesa.data_pagamento.desc()).all()
        itens = [{
            'descricao': r.descricao,
            'categoria': r.categoria.nome,
            'data': r.data_pagamento.strftime('%d/%m/%Y'),
            'valor': round(r.valor, 2),
        } for r in registros]
    else:
        registros = Receita.query.join(CategoriaReceita).filter(
            CategoriaReceita.nome.in_(categorias),
            extract('month', Receita.data_recebimento) == mes,
            extract('year', Receita.data_recebimento) == ano,
            Receita.user_id == current_user.id
        ).order_by(Receita.data_recebimento.desc()).all()
        itens = [{
            'descricao': r.descricao,
            'categoria': r.categoria.nome,
            'data': r.data_recebimento.strftime('%d/%m/%Y'),
            'valor': round(r.valor, 2),
        } for r in registros]

    return jsonify({'success': True, 'itens': itens})
