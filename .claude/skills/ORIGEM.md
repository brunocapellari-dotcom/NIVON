# Origem das skills de terceiros

Cópias sem alteração, tiradas do repositório original e verificadas antes de entrar.

| Skill | Origem | Commit | SHA-256 do SKILL.md | Licença | skillspector 2.13.8 (`--no-llm`) |
|---|---|---|---|---|---|
| `grilling` | github.com/mattpocock/skills, `skills/productivity/grilling` | de544d8daf3a6da0c6e55fee8b0c136bef0b1b8e | f0596f6b01bf15857a2f237f1243cb70e38663d6bf44f13955c83fb0263ca5bb | MIT | 8/100, SAFE (1 aviso médio EA2: "não pergunte ao usuário o que dá para pesquisar"; a própria skill exige confirmação antes de agir) |
| `grill-me` | github.com/mattpocock/skills, `skills/productivity/grill-me` | de544d8daf3a6da0c6e55fee8b0c136bef0b1b8e | caaf8b8de1684f96e26b28f3c29189db5c89cce4b73e1c93d86164f66ef88637 | MIT | 0/100, SAFE |


Regras adaptadas, sem cópia da skill:

| Item | Origem | Commit | SHA-256 do SKILL.md | Licença | skillspector 2.13.8 (`--no-llm`) | Onde entrou |
|---|---|---|---|---|---|---|
| regras do `ponytail` (texto traduzido e adaptado) | github.com/DietrichGebert/ponytail, `skills/ponytail` | c01848810e995f356b91dfcf5d1d24fa8c5dda67 | 9badd22a32e19cb884e46dfa8d3aae82bb81dfa5484105b8b4f0262df823a509 | MIT (Copyright (c) 2026 DietrichGebert) | 0/100, SAFE (também `ponytail-review`) | `AGENTS.md`, seção 5, "Menor mudança completa". Hooks JS, statusline e plugin **não** entram |

Regras (docs/DECISOES.md, 10/12/2026):
- Skill, plugin ou agente novo só entra depois de passar no `scripts/verificar_skills.sh` (recomendação SAFE), de ser lido inteiro e de ser aprovado pelo dono do projeto.
- Sempre do repositório original, nunca de cópia; registrar aqui commit e SHA-256.
- Atualizar = repetir a verificação. Nada de instalação automática (find-skills só para busca).

## Perfis locais da homologação

Base 465c0ba9, revisor-codex de e49ee63d. Adaptações locais sem commit, sem código de terceiros. SHA-256 dos perfis e skills NIVON verificados com SkillSpector 2.13.8 em modo local. Os TOML são derivados pelo gerador e conferidos byte a byte.

- `.agents/skills/nivon-aceite-de-entrega/SKILL.md` — `0cd096c15e29f067befd522162a7cf3351a081def83e476f3395a890f1a7df21`
- `.agents/skills/nivon-coleta-qualidade/SKILL.md` — `28b219914a99521f69bfcbea7361358cfa50efaf97d52de52309adde93e04c33`
- `.agents/skills/nivon-operacao/SKILL.md` — `79d7206d6b2c5e02320402422f3c63734e92e4b392bff35c2691ee8286ff1e05`
- `.agents/skills/nivon-relatorio-auditado/SKILL.md` — `a00cc8c73d46f22d793e84e6d6c8414afa62bc409766d6fd3d5f7fd9e179a5c7`
- `.claude/agents/analista-estatistico.md` — `d5658d32c59a5b2d299ea0a3cb7b52636558ea612277dd863096060256ec6605`
- `.claude/agents/auditor-arquitetura.md` — `fe52b569171f10a952a966c89aabe7e83317ea1bb2d6814f8188c6c76f2d034c`
- `.claude/agents/auditor-cobertura.md` — `842489fd78c1769a828f2a2b719779e1b22a11d68c8b1cee6d9b6c3c55e2a735`
- `.claude/agents/diagnosticador-coletas.md` — `d7f630b7b7e26ce9734d83e87445a955d5fe7b366380e9742218a23816a6804a`
- `.claude/agents/engenheiro-bigquery.md` — `9d2448e378dbdec364bfc23ace96d501ea56f6d6711b121f2d8f41a15c49b5c5`
- `.claude/agents/engenheiro-coletores.md` — `f4175dcaf5f64f6edc5b3bc785dea2dfdede1665fb85559c19e55c3c42f99fea`
- `.claude/agents/engenheiro-infra.md` — `4221f59e881dd7800d002a700cdf94bb121f357dff08c68f28bd7badd96d2121`
- `.claude/agents/engenheiro-relatorios.md` — `59a8e88f7bc8ab65f3c51f87c82ebc28c4492378f1eb89010cc2ce54c192a8f4`
- `.claude/agents/engenheiro-testes.md` — `38f53cc3e3e1cb231614f8dd231958025092224a9c406b508c78fd399eae1c93`
- `.claude/agents/revisor-codex.md` — `94b8c8cb0065d6a551debec277554e97eec533a233d4b6a4c519d4162e2477cc`
- `.claude/agents/revisor-dados.md` — `f783ed17572847ef8848f7693dff6f06d3859fb9d2f82a37080799da041a1c8c`
- `.claude/agents/revisor-relatorio.md` — `f84649f5e1ed33ad306dc6254b6cd8f8dc08b12e5a83818fa59bb8c910b14762`
- `.claude/agents/revisor-seguranca.md` — `1360370bcb2e0be20b3ce7d4cd4d22d13d4614b1fd8dd474b0e88d09fa10df20`
- `.claude/agents/vigia-divulgacoes.md` — `cb8fc9fd45c35b0d4047668d5ac94748389d86713a295735183f99d893d7f0a4`
