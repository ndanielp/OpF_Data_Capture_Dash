# Quickstart: Crescimento base 100

```bash
cd dashboard && .venv/bin/uvicorn server:app --reload --port 8000
```

1. Abrir `http://localhost:8000/v2/evolucao`: o bloco "Crescimento desde … · base 100" aparece no topo.
2. Trocar a data-base, o modo ("Todas" / "Só as que já existiam") e desligar um grupo.
3. "+ Adicionar instituição": Nubank, Mercado Pago; uma instituição pequena para ver "base < 30 mil".
4. Trocar a métrica na barra de filtros (inclusive chamadas de API na escala por consentimento).
5. "Copiar como imagem" do bloco e "Exportar CSV".
6. 1280 × 800 e 390 px sem rolagem lateral.

Conferir SC-001: índice do Ecossistema no último mês = total no último mês ÷ total na data-base × 100.

```bash
cd dashboard && .venv/bin/python -m pytest tests -q
```
