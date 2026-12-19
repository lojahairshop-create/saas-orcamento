"""Motor de planificação de chapas dobradas (Etapa C).

Suporta:
- Múltiplas dobras (perfis L, U, C, Z, cartola/ômega e canais) por trechos entre
  tangências ou por cotas externas até vértices virtuais.
- Tabela parametrizada e calibrada de dobra por material, espessura, raio interno
  e ferramenta (sem jamais presumir fator K ou dimensões ausentes).
- Posições exatas das linhas de dobra no blank desenvolvido.
- Recortes e furos confirmados no blank, com cálculo de área líquida, perímetro
  total de corte laser, entradas e verificação de distância mínima à linha de dobra.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import math
import unicodedata
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CASAS_DECIMAIS_DOBRA = 4
QUANTUM_DECIMAL_DOBRA = Decimal('0.0001')
ESPESSURA_MIN_MM = Decimal('0.0001')
ESPESSURA_MAX_MM = Decimal('100')
RAIO_INTERNO_MIN_MM = Decimal('0')
RAIO_INTERNO_MAX_MM = Decimal('500')
FATOR_K_MIN = Decimal('0')
FATOR_K_MAX = Decimal('0.5')
MATRIZ_V_MIN_MM = Decimal('0.0001')
MATRIZ_V_MAX_MM = Decimal('500')
DEDUCAO_90_MIN_MM = Decimal('0')
DEDUCAO_90_MAX_MM = Decimal('500')


def _para_decimal(valor: float) -> Optional[Decimal]:
    if isinstance(valor, bool) or valor is None:
        return None
    if not isinstance(valor, (int, float, Decimal)):
        return None
    if isinstance(valor, float) and not math.isfinite(valor):
        return None
    try:
        dec = valor if isinstance(valor, Decimal) else Decimal(str(valor))
    except InvalidOperation:
        return None
    if not dec.is_finite():
        return None
    return Decimal('0') if dec == 0 else dec


def decimal_exato_dobra(valor: float, campo: str) -> Decimal:
    """Converte número para Decimal garantindo no máximo 4 casas decimais sem arredondar."""
    dec = _para_decimal(valor)
    if dec is None:
        raise ValueError(f'{campo} deve ser um número finito válido.')
    try:
        quantizado = dec.quantize(QUANTUM_DECIMAL_DOBRA)
    except InvalidOperation:
        raise ValueError(f'{campo} fora dos limites de precisão.') from None
    if dec != quantizado:
        raise ValueError(
            f'{campo} aceita no máximo {CASAS_DECIMAIS_DOBRA} casas decimais '
            '(valores não são arredondados silenciosamente).'
        )
    return Decimal('0') if dec == 0 else dec


def decimal_compativel_dobra(valor: float) -> Optional[Decimal]:
    """Retorna Decimal exato se compatível com a escala de calibração (<= 4 casas), ou None."""
    dec = _para_decimal(valor)
    if dec is None:
        return None
    try:
        if dec != dec.quantize(QUANTUM_DECIMAL_DOBRA):
            return None
    except InvalidOperation:
        return None
    return Decimal('0') if dec == 0 else dec


def _norm_key(value: Optional[str]) -> str:
    txt = unicodedata.normalize('NFC', value or '').strip().upper()
    return ''.join(c for c in unicodedata.normalize('NFKD', txt) if not unicodedata.combining(c))


class _Estrito(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, allow_inf_nan=False)


class CondicaoDobra(_Estrito):
    """Entrada calibrada de dobra para uma combinação específica de processo."""
    material: str = Field(min_length=1, max_length=120)
    espessura_mm: float = Field(ge=0.0001, le=100)
    raio_interno_mm: float = Field(ge=0, le=500)
    ferramenta: str = Field(min_length=1, max_length=120)
    fator_k: float = Field(ge=0, le=0.5)
    matriz_v_mm: Optional[float] = Field(default=None, ge=0.0001, le=500)
    deducao_dobra_90_mm: Optional[float] = Field(default=None, ge=0, le=500)
    metodo: Literal['air_bending', 'bottoming', 'coining'] = 'air_bending'
    origem_calibracao: str = Field(min_length=1, max_length=250)

    @field_validator('material', 'ferramenta', 'origem_calibracao')
    @classmethod
    def _texto_nao_vazio(cls, v: str) -> str:
        limpo = v.strip()
        if not limpo:
            raise ValueError('Campo de texto obrigatório não pode ficar em branco.')
        return limpo

    @field_validator('espessura_mm', 'raio_interno_mm', 'fator_k', 'matriz_v_mm', 'deducao_dobra_90_mm')
    @classmethod
    def _precisao_exata_sem_arredondamento(cls, v: Optional[float], info) -> Optional[float]:
        if v is None:
            return None
        dec = decimal_exato_dobra(v, info.field_name)
        return float(dec)

    @model_validator(mode='after')
    def _validar_consistencia_fisica(self) -> 'CondicaoDobra':
        esp = decimal_exato_dobra(self.espessura_mm, 'espessura_mm')
        raio = decimal_exato_dobra(self.raio_interno_mm, 'raio_interno_mm')
        k = decimal_exato_dobra(self.fator_k, 'fator_k')
        if not (ESPESSURA_MIN_MM <= esp <= ESPESSURA_MAX_MM):
            raise ValueError('espessura_mm fora do intervalo válido [0.0001, 100].')
        if not (RAIO_INTERNO_MIN_MM <= raio <= RAIO_INTERNO_MAX_MM):
            raise ValueError('raio_interno_mm fora do intervalo válido [0, 500].')
        if not (FATOR_K_MIN <= k <= FATOR_K_MAX):
            raise ValueError('fator_k fora do intervalo válido [0, 0.5].')
        if self.matriz_v_mm is not None:
            mv = decimal_exato_dobra(self.matriz_v_mm, 'matriz_v_mm')
            if not (MATRIZ_V_MIN_MM <= mv <= MATRIZ_V_MAX_MM):
                raise ValueError('matriz_v_mm fora do intervalo válido [0.0001, 500].')
        if self.deducao_dobra_90_mm is not None:
            bd = decimal_exato_dobra(self.deducao_dobra_90_mm, 'deducao_dobra_90_mm')
            if not (DEDUCAO_90_MIN_MM <= bd <= DEDUCAO_90_MAX_MM):
                raise ValueError('deducao_dobra_90_mm fora do intervalo válido [0, 500].')
            limite_fisico = Decimal('2') * (raio + esp)
            if bd >= limite_fisico:
                raise ValueError(
                    'deducao_dobra_90_mm deve ser estritamente menor que 2 × (raio_interno_mm + espessura_mm) '
                    f'({limite_fisico} mm) para manter arco neutro positivo a 90°.'
                )
        return self


class TabelaDobra(_Estrito):
    """Conjunto de condições calibradas de dobra cadastradas pelo operador/fábrica."""
    condicoes: list[CondicaoDobra] = Field(default_factory=list)

    def buscar_correspondencias(
        self,
        material: Optional[str],
        espessura_mm: float,
        raio_interno_mm: float,
        ferramenta: Optional[str] = None,
    ) -> list[CondicaoDobra]:
        """Retorna todas as correspondências exatas (sem interpolar, arredondar nem presumir)."""
        mat_k = _norm_key(material)
        esp_dec = decimal_compativel_dobra(espessura_mm)
        raio_dec = decimal_compativel_dobra(raio_interno_mm)
        if not mat_k or esp_dec is None or raio_dec is None:
            return []
        ferr_k = _norm_key(ferramenta) if ferramenta else ''
        matches = []
        for c in self.condicoes:
            if _norm_key(c.material) != mat_k:
                continue
            if _para_decimal(c.espessura_mm) != esp_dec:
                continue
            if _para_decimal(c.raio_interno_mm) != raio_dec:
                continue
            if ferr_k and _norm_key(c.ferramenta) != ferr_k:
                continue
            matches.append(c)
        return matches

    def buscar_unica(
        self,
        material: Optional[str],
        espessura_mm: float,
        raio_interno_mm: float,
        ferramenta: Optional[str] = None,
    ) -> Optional[CondicaoDobra]:
        """Retorna correspondência única e exata; nunca interpola nem escolhe arbitrariamente."""
        matches = self.buscar_correspondencias(material, espessura_mm, raio_interno_mm, ferramenta)
        if len(matches) != 1:
            return None
        return matches[0]


class RecorteFuroBlank(_Estrito):
    """Furo ou recorte interno confirmado no blank planificado."""
    tipo: Literal['furo_circular', 'recorte_retangular', 'oblongo']
    quantidade: int = Field(default=1, ge=1, le=500)
    diametro_mm: Optional[float] = Field(default=None, gt=0, le=5000)
    largura_mm: Optional[float] = Field(default=None, gt=0, le=20000)
    comprimento_mm: Optional[float] = Field(default=None, gt=0, le=20000)
    distancia_linha_dobra_mm: Optional[float] = Field(default=None, ge=0, le=20000)
    evidencia: str = Field(min_length=1, max_length=250)


def calcular_geometria_recorte(recorte: RecorteFuroBlank) -> tuple[float, float, int]:
    """Retorna (area_total_mm2, perimetro_total_mm, entradas_laser) para um recorte/furo."""
    q = recorte.quantidade
    if recorte.tipo == 'furo_circular':
        if recorte.diametro_mm is None:
            raise ValueError('Furo circular exige diametro_mm.')
        r = recorte.diametro_mm / 2.0
        return (q * math.pi * r * r, q * math.pi * recorte.diametro_mm, q)
    if recorte.tipo == 'recorte_retangular':
        if recorte.largura_mm is None or recorte.comprimento_mm is None:
            raise ValueError('Recorte retangular exige largura_mm e comprimento_mm.')
        return (
            q * recorte.largura_mm * recorte.comprimento_mm,
            q * 2.0 * (recorte.largura_mm + recorte.comprimento_mm),
            q,
        )
    # oblongo (slot): largura_mm = largura (diâmetro das extremidades), comprimento_mm = comprimento total
    if recorte.largura_mm is None or recorte.comprimento_mm is None:
        raise ValueError('Oblongo exige largura_mm e comprimento_mm.')
    if recorte.comprimento_mm < recorte.largura_mm:
        raise ValueError('Oblongo exige comprimento_mm >= largura_mm.')
    d = recorte.largura_mm
    reta = recorte.comprimento_mm - d
    r = d / 2.0
    area_u = math.pi * r * r + reta * d
    perim_u = math.pi * d + 2.0 * reta
    return (q * area_u, q * perim_u, q)


def resolver_parametros_dobra(
    dobras,
    espessura_mm: float,
    fator_k_global: Optional[float],
    evidencia_fator_k: str,
    tabela_dobra: Optional[TabelaDobra] = None,
    material: Optional[str] = None,
    ferramenta: Optional[str] = None,
) -> tuple[Optional[list[dict]], Optional[str]]:
    """Resolve K (e eventual dedução empírica 90°) para cada dobra sem presumir valores."""
    resolvidas = []
    for idx, d in enumerate(dobras):
        ang = d.angulo_dobra_graus
        ri = d.raio_interno_mm
        if ang is None or not 0 < ang < 180 or ri is None or ri < 0 or not d.evidencia.strip():
            return None, 'Ângulo de dobra, raio interno ou evidência ausente.'

        d_k = getattr(d, 'fator_k', None)
        d_ferr = getattr(d, 'ferramenta', None) or ferramenta
        d_ev_k = getattr(d, 'evidencia_fator_k', '') or ''
        origem_k = None
        deducao_empirica_90 = None
        cond_calibrada = None

        if d_k is not None:
            if not 0 <= d_k <= 0.5 or not (d_ev_k.strip() or evidencia_fator_k.strip()):
                return None, f'Fator K da dobra {idx + 1} sem valor válido ou evidência.'
            k_final = float(d_k)
            origem_k = 'dobra_explicita'
            ev_final = d_ev_k.strip() or evidencia_fator_k.strip()
        elif fator_k_global is not None and evidencia_fator_k.strip():
            if not 0 <= fator_k_global <= 0.5:
                return None, 'Fator K documentado fora do intervalo válido [0, 0.5].'
            k_final = float(fator_k_global)
            origem_k = 'perfil_explicito'
            ev_final = evidencia_fator_k.strip()
        elif tabela_dobra is not None:
            correspondencias = tabela_dobra.buscar_correspondencias(material, espessura_mm, ri, d_ferr)
            if len(correspondencias) > 1:
                ferramentas = ', '.join(sorted({c.ferramenta for c in correspondencias}))
                return (
                    None,
                    f'Correspondência ambígua na tabela de dobra para dobra {idx + 1} '
                    f'({len(correspondencias)} condições encontradas: {ferramentas} para '
                    f'material={material or "?"}, t={espessura_mm}mm, R={ri}mm). '
                    'Informe a ferramenta específica; o fator K não será presumido.',
                )
            if len(correspondencias) == 0:
                return (
                    None,
                    f'Condição calibrada única não encontrada na tabela de dobra para dobra {idx + 1} '
                    f'(material={material or "?"}, t={espessura_mm}mm, R={ri}mm, ferramenta={d_ferr or "não informada"}). '
                    'Fator K não será presumido nem interpolado.',
                )
            cond = correspondencias[0]
            cond_calibrada = cond
            k_final = cond.fator_k
            origem_k = 'tabela_calibrada'
            ev_final = f'{cond.ferramenta}: {cond.origem_calibracao}'
            if cond.deducao_dobra_90_mm is not None and math.isclose(ang, 90.0, abs_tol=1e-4):
                deducao_empirica_90 = cond.deducao_dobra_90_mm
        else:
            return None, 'Fator K documentado para material, raio e ferramenta necessário; não será presumido.'

        recuo = (ri + espessura_mm) * math.tan(math.radians(ang) / 2.0)
        arco = math.radians(ang) * (ri + k_final * espessura_mm)
        deducao = deducao_empirica_90 if deducao_empirica_90 is not None else (2.0 * recuo - arco)
        # Se houver dedução empírica 90°, derivar BA consistente: BA = 2*OSSB - BD
        if deducao_empirica_90 is not None:
            arco = 2.0 * recuo - deducao_empirica_90
            if arco <= 0:
                return None, f'Dedução empírica de dobra inválida na dobra {idx + 1}.'

        item_resolvido = {
            'indice': idx + 1,
            'angulo_dobra_graus': ang,
            'raio_interno_mm': ri,
            'direcao': getattr(d, 'direcao', None),
            'fator_k': k_final,
            'origem_k': origem_k,
            'evidencia_fator_k': ev_final,
            'recuo_externo_mm': recuo,
            'arco_neutro_mm': arco,
            'deducao_dobra_mm': deducao,
        }
        if cond_calibrada is not None:
            item_resolvido['ferramenta'] = cond_calibrada.ferramenta
            item_resolvido['metodo'] = cond_calibrada.metodo
            item_resolvido['matriz_v_mm'] = cond_calibrada.matriz_v_mm
        resolvidas.append(item_resolvido)
    return resolvidas, None


def calcular_trechos_abas_externas(
    abas_externas_mm: list[float],
    dobras_resolvidas: list[dict],
    cotagem_dobras_opostas_confirmada: bool = False,
) -> tuple[Optional[list[float]], Optional[str]]:
    """Converte N+1 abas externas (até vértices virtuais) em N+1 trechos retos entre tangências.

    Para múltiplas dobras:
    - Primeira aba desconta OSSB[0].
    - Cada alma intermediária k desconta OSSB[k-1] + OSSB[k].
    - Última aba desconta OSSB[N-1].
    Quando há inversão de sentido entre dobras adjacentes (ex.: perfil Z), exige
    confirmação explícita de que as cotas intermediárias são entre vértices virtuais.
    """
    n_dobras = len(dobras_resolvidas)
    if len(abas_externas_mm) != n_dobras + 1:
        if n_dobras == 1:
            return None, 'Cotas externas somente para uma dobra, com duas abas até o vértice virtual e evidência.'
        return None, f'Para {n_dobras} dobras por abas externas, informe exatamente {n_dobras + 1} segmentos externos.'

    if any(v is None or not math.isfinite(v) or v <= 0 for v in abas_externas_mm):
        return None, 'Todas as abas externas devem ser positivas e finitas.'

    # Verificar inversão de sentido em dobras adjacentes (perfil Z / contra-dobra)
    for i in range(n_dobras - 1):
        d1 = dobras_resolvidas[i].get('direcao')
        d2 = dobras_resolvidas[i + 1].get('direcao')
        if d1 and d2 and d1 != d2 and not cotagem_dobras_opostas_confirmada:
            return (
                None,
                f'Dobras {i + 1} e {i + 2} possuem sentidos opostos (ex.: perfil Z). '
                'Confirme cotagem entre vértices virtuais ou informe trechos entre tangências.',
            )

    trechos = []
    for j, aba in enumerate(abas_externas_mm):
        desconto = 0.0
        if j > 0:
            desconto += dobras_resolvidas[j - 1]['recuo_externo_mm']
        if j < n_dobras:
            desconto += dobras_resolvidas[j]['recuo_externo_mm']
        reta = aba - desconto
        if not math.isfinite(reta) or reta < -1e-9:
            return None, 'Abas externas incompatíveis com raio, espessura e ângulo.'
        trechos.append(max(0.0, reta))
    return trechos, None


def calcular_linhas_dobra(trechos: list[float], dobras_resolvidas: list[dict]) -> list[float]:
    """Retorna a coordenada acumulada (mm) do centro de cada linha de dobra ao longo do blank."""
    pos = 0.0
    linhas = []
    for i, d in enumerate(dobras_resolvidas):
        pos += trechos[i]
        linhas.append(round(pos + d['arco_neutro_mm'] * 0.5, 4))
        pos += d['arco_neutro_mm']
    return linhas


def avaliar_recortes_blank(
    largura_mm: float,
    comprimento_mm: float,
    espessura_mm: float,
    dobras_resolvidas: list[dict],
    recortes: list[RecorteFuroBlank],
) -> tuple[dict, Optional[str]]:
    """Calcula área líquida, perímetro total, entradas laser e alertas de deformação perto de dobras."""
    area_bruta = largura_mm * comprimento_mm
    perimetro_externo = 2.0 * (largura_mm + comprimento_mm)
    area_recortes = 0.0
    perimetro_recortes = 0.0
    entradas_recortes = 0
    alertas = []

    max_raio = max((d['raio_interno_mm'] for d in dobras_resolvidas), default=0.0)
    dist_min_segura = 2.0 * espessura_mm + max_raio

    for idx, rec in enumerate(recortes, 1):
        try:
            a, p, ent = calcular_geometria_recorte(rec)
        except ValueError as exc:
            return {}, str(exc)
        if not rec.evidencia.strip():
            return {}, f'Recorte/furo {idx}: evidência no desenho obrigatória.'
        # Sem coordenadas, estes são apenas limites dimensionais necessários,
        # não uma validação de posicionamento, sobreposição ou distância à borda.
        if rec.tipo == 'furo_circular':
            cabe = rec.diametro_mm < min(largura_mm, comprimento_mm)
        else:
            menor = min(rec.largura_mm, rec.comprimento_mm)
            maior = max(rec.largura_mm, rec.comprimento_mm)
            cabe = menor < min(largura_mm, comprimento_mm) and maior < math.hypot(largura_mm, comprimento_mm)
        if not cabe:
            return {}, f'Recorte/furo {idx}: dimensões incompatíveis com o blank.'
        area_recortes += a
        perimetro_recortes += p
        entradas_recortes += ent
        if rec.distancia_linha_dobra_mm is not None and rec.distancia_linha_dobra_mm < dist_min_segura:
            alertas.append(
                f'Recorte/furo {idx} ({rec.tipo}) está a {rec.distancia_linha_dobra_mm:.2f} mm da linha de dobra '
                f'(mínimo recomendado 2t+R = {dist_min_segura:.2f} mm): risco de deformação na dobra.'
            )

    if area_recortes >= area_bruta:
        return {}, 'Área dos recortes/furos excede ou iguala a área do blank.'

    return {
        'area_bruta_blank_mm2': round(area_bruta, 4),
        'area_recortes_mm2': round(area_recortes, 4),
        'area_liquida_blank_mm2': round(area_bruta - area_recortes, 4),
        'perimetro_blank_mm': round(perimetro_externo + perimetro_recortes, 4),
        'entradas_laser': 1 + entradas_recortes,
        'alertas_fabricacao': alertas,
    }, None
