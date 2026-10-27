# Manutenção de segurança da VPS — 23/10/2026

As aplicações foram atualizadas e os 27 contêineres voltaram a funcionar. A correção urgente do PHP foi aplicada nos três serviços do FinPulse. A validação final de 30 minutos foi concluída: 432 verificações HTTP aprovadas, com os 27 contêineres estáveis e sem reinícios inesperados ou eventos de falta de memória.

## Alterações aplicadas

| Área | Resultado |
|---|---|
| FinPulse | PHP 8.3.33 → 8.5.12 na API/FPM, coletor e agendador; Guzzle 7.16.0 e PSR-7 2.13.2; Python 3.12.15; Nginx 1.30.6 |
| PHP e operação | `session.upload_progress.enabled=0`; `memory_limit=128M`; limites de contêiner de 1 GiB/256 MiB/256 MiB; limite de 128 processos; logs de 10 MiB × 3; coletor retenta falhas transitórias após 30 segundos |
| Sítio | Node 24.22.1; npm/Corepack/Yarn removidos da imagem de produção, pois a aplicação não tem dependências npm |
| Lume | Python 3.14.9; Node 24.22.1 no build; Nginx sem privilégios 1.30.6; correções no lockfile do frontend; ferramentas/cache de build removidos da imagem da API |
| Vigil e Relay | Compilação com Go 1.27.3; pgx 5.11.0 e bibliotecas Go corrigidas; APIs, workers, exportador e demonstração recriados |
| Observabilidade | Prometheus 3.15.1, Grafana 13.2.4, cAdvisor 0.60.6 e Node Exporter 1.12.1 |
| Bancos e suporte | PostgreSQL 16.15/17.11, MariaDB 11.4.13 e Redis 7.4.11 preservados nas linhas existentes; imagens atualizadas/fixadas; Mailpit 1.31.6 e Certbot 5.8.0 |
| Host | 34 pacotes atualizados; Docker 29.9.2, containerd 2.4.2, Compose 5.6.1 e Buildx 0.38.1 |
| SSH | Porta 2277 mantida; login root, senha e autenticação interativa desativados; chave pública habilitada; configuração efetiva validada |
| Firewall/rede | UFW ativo, entrada/roteamento negados por padrão; TCP 2277/80/443 liberados em IPv4/IPv6; bancos/FPM/Redis sem publicação pública |

As bases externas foram fixadas por versão e digest OCI. Foram substituídas as imagens de 26 dos 27 serviços; o Node Exporter já usava a versão/digest escolhidos e recebeu apenas a nova configuração de rede. Os volumes persistentes mantiveram suas identidades. Não foram executadas migrações de esquema nas aplicações de produção.

A autenticação SSH por senha permanecia habilitada efetivamente por um include do cloud-init. O arquivo `/etc/ssh/sshd_config.d/00-vps-security.conf` corrige a precedência. Antes da alteração foram confirmados `authorized_keys` e autenticações recentes por chave para `luan`; a configuração anterior foi criptografada para recuperação.

Os coletores de host estão na rede interna `vigil-host-metrics`, compartilhada somente por Prometheus, cAdvisor e Node Exporter. Prometheus continua nas redes necessárias para coletar Vigil, Relay e Lume. Alertmanager permanece parado; esta manutenção não ativou notificações.

## Validação

Observação final em 23/10/2026, das 01:02:25 às 01:32:26 (CEST, Europe/Berlin): 54 amostras, 1805 segundos, 432 verificações HTTP, zero falhas, zero contêineres ausentes ou não saudáveis, zero mudanças de imagem/identidade ou reinícios. Os seis alvos do Prometheus estavam saudáveis na conferência final. Evidências privadas: [resumo da observação](.vps-maintenance/20261023/observation-summary.json) e [verificação final](.vps-maintenance/20261023/verification-final.json).

- PHP: 39 testes, 102 asserções, análise estática e estilo aprovados sob PHP 8.5.12; requisitos reais de plataforma conferidos.
- Recuperação do coletor: falha inicial de banco simulada em ambiente descartável, seguida de coleta bem-sucedida por retry automático.
- Fluxo FPM isolado com banco restaurado: saúde, cadastro, login, perfil e rejeição de acesso sem autenticação aprovados.
- Worker Python do FinPulse: 14 testes, lint e tipagem aprovados. Instalações de dependências agora falham explicitamente e produção usa um arquivo de versões fixadas.
- Sítio: sete testes aprovados na imagem final.
- Lume: 31 testes com MariaDB descartável; nove testes de frontend; lint, tipagem e build aprovados; API final validada contra banco restaurado.
- Vigil e Relay: testes de integração PostgreSQL, detector de condições de corrida e `go vet` aprovados com as dependências atualizadas.
- Nginx e Prometheus: configurações e regras verificadas; seis alvos do Prometheus saudáveis.
- Endpoints públicos e portas conferidos. Grafana rejeita `/api/search` sem credenciais com HTTP 401. Indicadores e histórico do FinPulse retornam JSON válido.
- Renovação simulada dos dois conjuntos de certificados aprovada; o certificado de origem consultado permanece válido até 20/12/2026.
- As imagens próprias finais de PHP, IA, Sítio, Lume, Vigil e Relay passaram sem ocorrências altas/críticas com correção disponível nas verificações finais do Trivy.

## Backups e recuperação

Backups criptografados foram criados para PostgreSQL, MariaDB, SQLite, Redis, configuração e certificados. Grafana e Prometheus tiveram cópias consistentes durante uma pausa controlada. Foram efetivamente restaurados os três PostgreSQL; Lume passou na verificação de prontidão da API com MariaDB restaurado; SQLite/Grafana passaram em integridade; blocos restaurados do Prometheus foram lidos pelo `promtool`.

A rotina `ops/vps-backup.sh` foi agendada às 03:45, horário local, com bloqueio contra sobreposição, conclusão atômica, SHA-256 e retenção de 30 dias. A rotina existente do Vigil às 03:15 foi preservada. Não existe destino externo configurado: perda da VPS ainda exige cópias externas dos arquivos criptografados e da identidade age, armazenadas separadamente.

Os registros privados ficam em `/home/luan/projects/.vps-maintenance/20261023`. Imagens anteriores foram preservadas como `vps-backup/<nome-do-contêiner>:20261023`. A imagem antiga ausente do gateway do FinPulse foi preservada por snapshot do contêiner antes da troca. Não republicar PHP 8.3.33 como rollback.

## Limitações e acompanhamento

- Mantidas as imagens oficiais estáveis de terceiros, conforme escolha do usuário. Algumas ainda apresentam avisos em componentes internos. O isolamento reduz exposição e não equivale à correção desses componentes. Detalhes: [avisos dos fornecedores](.vps-maintenance/20261023/VENDOR-FINDINGS.md).
- Quinze atualizações não relacionadas a segurança ficaram adiadas pelo faseamento normal do Ubuntu, incluindo systemd e cloud-init. Não foi forçado o mecanismo de rollout. [Documentação do Ubuntu](https://ubuntu.com/server/docs/explanation/software/about-apt-upgrade-and-phased-updates/).
- Kernel em execução e esperado coincidem; o sistema não criou aviso de reinicialização obrigatória. Serviços foram reiniciados conforme política do `needrestart`. D-Bus, logind e algumas sessões/serviços locais continuam na lista de reinícios adiados pela distribuição; uma futura reconexão/reinicialização também renovará essas sessões.
- Após o reinício dos serviços do host, `systemd-networkd-wait-online.service` registrou timeout na espera de `eth0`, que permanece `routable` com endereços e rotas presentes. As aplicações e os seis alvos do Prometheus seguem disponíveis. Esse aviso de inicialização permanece documentado para revisão da configuração de rede; não foi reiniciada a interface durante a validação final.
- Publicações futuras de portas Docker precisam de revisão específica: o encaminhamento do Docker pode anteceder as regras INPUT do UFW. [Documentação do Docker](https://docs.docker.com/engine/network/packet-filtering-firewalls/).
- Esta manutenção e as consultas de logs não constituem auditoria forense nem comprovam ausência de exploração anterior.

Procedimentos reutilizáveis: [operações da VPS](../../ops/vps/README.md). As alterações dos seis projetos são versionadas nos respectivos repositórios; as implantações foram explícitas, sem disparar o hook de pós-commit do FinPulse. A cópia deste relatório no diretório raiz da VPS usa `ops/README.md` para o runbook. As referências a `.vps-maintenance` identificam evidências locais privadas, que não são publicadas no Git.
