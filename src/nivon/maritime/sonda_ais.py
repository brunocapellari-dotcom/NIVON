"""Sonda AIS (AISStream): quantos navios aparecem em cada porto em N minutos.

Teste de cobertura antes de ligar a coleta: responde se o AISStream recebe sinal suficiente nos
portos do line-up (no Norte as antenas terrestres são poucas). Não grava nada; imprime só contagens
agregadas por porto. A chave vem da variável AISSTREAM_API_KEY (lida do Secret Manager pelo
scripts/teste_ais.sh) e nunca é impressa.

Caixas = áreas amplas de captura (porto + fundeio), não geofences operacionais: "parado" aqui é
velocidade < 1 nó ou status AIS fundeado/atracado, só para medir cobertura.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time

URL = "wss://stream.aisstream.io/v0/stream"

# (porto, [[lat_min, lon_min], [lat_max, lon_max]]); a ordem resolve sobreposição (1ª caixa vence).
PORTOS = (
    ("São Francisco do Sul", [[-26.60, -48.80], [-26.05, -48.20]]),
    ("Paranaguá", [[-26.05, -49.10], [-24.90, -47.90]]),
    ("Santos", [[-24.50, -46.90], [-23.40, -45.70]]),
    ("Tubarão / Vitória", [[-20.60, -40.45], [-20.00, -39.90]]),
    ("Itaqui", [[-3.20, -45.00], [-2.00, -43.80]]),
    ("Vila do Conde", [[-2.20, -49.20], [-0.90, -48.20]]),
    ("Santarém", [[-2.90, -55.20], [-1.90, -54.20]]),
    ("Itacoatiara", [[-3.40, -58.80], [-2.90, -58.10]]),
)
PARADO_NOS = 1.0
STATUS_PARADO = {1, 5}  # 1 = fundeado, 5 = atracado (AIS)


def porto_de(lat: float, lon: float) -> str | None:
    for nome, ((la0, lo0), (la1, lo1)) in PORTOS:
        if la0 <= lat <= la1 and lo0 <= lon <= lo1:
            return nome
    return None


def assinatura(chave: str) -> dict:
    if not chave:
        raise ValueError("AISSTREAM_API_KEY ausente")
    return {"APIKey": chave, "BoundingBoxes": [caixa for _, caixa in PORTOS],
            "FilterMessageTypes": ["PositionReport", "ShipStaticData"]}


class Contagem:
    def __init__(self) -> None:
        self.mensagens = 0
        self.navios: dict[str, set] = {n: set() for n, _ in PORTOS}
        self.parados: dict[str, set] = {n: set() for n, _ in PORTOS}
        self.carga: set = set()  # MMSI com tipo AIS 70-89 (carga/tanque), visto em ShipStaticData
        self.erros = 0

    def registrar(self, msg: dict) -> None:
        self.mensagens += 1
        meta = msg.get("MetaData") or {}
        mmsi = str(meta.get("MMSI") or "")
        if not mmsi:
            return
        tipo = msg.get("MessageType")
        corpo = (msg.get("Message") or {}).get(tipo) or {}
        if tipo == "ShipStaticData":
            t = corpo.get("Type")
            if isinstance(t, int) and 70 <= t <= 89:
                self.carga.add(mmsi)
            return
        if tipo != "PositionReport":
            return
        try:
            lat, lon = float(meta.get("latitude")), float(meta.get("longitude"))
        except (TypeError, ValueError):
            return
        porto = porto_de(lat, lon)
        if porto is None:
            return
        self.navios[porto].add(mmsi)
        sog, st = corpo.get("Sog"), corpo.get("NavigationalStatus")
        if (isinstance(sog, (int, float)) and sog < PARADO_NOS) or st in STATUS_PARADO:
            self.parados[porto].add(mmsi)

    def relatorio(self, minutos: float) -> str:
        linhas = [f"Mensagens recebidas em {minutos:.0f} min: {self.mensagens}", "",
                  f"{'Porto':<22}{'navios':>8}{'parados':>9}{'de carga':>10}"]
        for nome, _ in PORTOS:
            v, p = self.navios[nome], self.parados[nome]
            linhas.append(f"{nome:<22}{len(v):>8}{len(p):>9}{len(p & self.carga):>10}")
        linhas += ["", "'de carga' só conta navios cujo cadastro (ShipStaticData) chegou no período."]
        return "\n".join(linhas)


async def ouvir(chave: str, minutos: float, contagem: Contagem) -> None:
    import websockets  # instalado pelo scripts/teste_ais.sh

    fim = time.monotonic() + minutos * 60
    while time.monotonic() < fim:
        try:
            async with websockets.connect(URL, open_timeout=30) as ws:
                await ws.send(json.dumps(assinatura(chave)))
                while time.monotonic() < fim:
                    try:
                        bruto = await asyncio.wait_for(ws.recv(), timeout=max(1.0, fim - time.monotonic()))
                    except asyncio.TimeoutError:
                        break
                    try:
                        msg = json.loads(bruto)
                    except (TypeError, ValueError):
                        continue
                    if isinstance(msg, dict) and msg.get("error"):
                        raise RuntimeError("AISStream recusou a assinatura (chave inválida?)")
                    if isinstance(msg, dict):
                        contagem.registrar(msg)
        except RuntimeError:
            raise
        except Exception as exc:  # queda de conexão: reconecta até o fim do tempo
            contagem.erros += 1
            print(f"conexão caiu ({type(exc).__name__}); reconectando...", file=sys.stderr)
            await asyncio.sleep(5)


def main(argv=None) -> int:
    a = argparse.ArgumentParser(description="Sonda de cobertura AIS por porto")
    a.add_argument("--minutos", type=float, default=15)
    args = a.parse_args(argv)
    chave = os.environ.get("AISSTREAM_API_KEY", "").strip()
    contagem = Contagem()
    try:
        asyncio.run(ouvir(chave, args.minutos, contagem))
    except (ValueError, RuntimeError) as exc:
        print(f"ERRO: {exc}")
        return 2
    print(contagem.relatorio(args.minutos))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
