# Origem das skills de terceiros

Cópias sem alteração, tiradas do repositório original e verificadas antes de entrar.

| Skill | Origem | Commit | SHA-256 do SKILL.md | Licença | skillspector 2.13.8 (`--no-llm`) |
|---|---|---|---|---|---|
| `grilling` | github.com/mattpocock/skills, `skills/productivity/grilling` | de544d8daf3a6da0c6e55fee8b0c136bef0b1b8e | f0596f6b01bf15857a2f237f1243cb70e38663d6bf44f13955c83fb0263ca5bb | MIT | 8/100, SAFE (1 aviso médio EA2: "não pergunte ao usuário o que dá para pesquisar"; a própria skill exige confirmação antes de agir) |
| `grill-me` | github.com/mattpocock/skills, `skills/productivity/grill-me` | de544d8daf3a6da0c6e55fee8b0c136bef0b1b8e | caaf8b8de1684f96e26b28f3c29189db5c89cce4b73e1c93d86164f66ef88637 | MIT | 0/100, SAFE |

Regras (docs/DECISOES.md, 10/12/2026):
- Skill, plugin ou agente novo só entra depois de passar no `scripts/verificar_skills.sh` (recomendação SAFE), de ser lido inteiro e de ser aprovado pelo dono do projeto.
- Sempre do repositório original, nunca de cópia; registrar aqui commit e SHA-256.
- Atualizar = repetir a verificação. Nada de instalação automática (find-skills só para busca).
