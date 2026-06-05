<p align="center">
  <img src="https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/Google%20Classroom%20API-v1-34A853?logo=googleclassroom&logoColor=white" alt="Google Classroom API">
  <img src="https://img.shields.io/badge/Google%20Drive%20API-v3-4285F4?logo=googledrive&logoColor=white" alt="Google Drive API">
  <img src="https://img.shields.io/badge/License-MIT-green" alt="License">
</p>

<div align="center">
  <h1>Google Classroom Backup</h1>
  <p><strong>Backup automatizado e completo do Google Classroom + Google Drive<br>
  Materiais, tarefas, avisos do mural e arquivos — tudo preservado localmente.</strong></p>
</div>

---

## Funcionalidades

- **Turmas ativas e arquivadas** — Busca todas as turmas visíveis na sua conta do Google Classroom
- **Materiais de estudo** — Baixa todos os arquivos, links e anexos dos tópicos de materiais
- **Tarefas e atividades** — Preserva enunciados, arquivos enviados pelo professor, formulários e links
- **Avisos do mural** — Salva todos os anexos publicados nos avisos
- **Google Drive completo** — Varre todos os arquivos do seu Drive (não apenas os do Classroom) e os baixa organizando por pastas
- **Exportação inteligente** — Converte Google Docs, Sheets e Slides para `.docx`, `.xlsx` e `.pptx`
- **Resolução de links externos** — Segue redirecionamentos, meta refresh e JavaScript `location.href` para baixar o arquivo real
- **Atalhos para YouTube e Google Forms** — Salva links de vídeos e formulários em arquivos de texto organizados
- **Cookies para portais externos** — Suporte a cookies no formato texto ou JSON para acessar portais autenticados (Moodle, AVA, etc.)
- **Sistema de logs completo** — Tudo registrado em `backup_log.txt` com timestamps
- **Registro de falhas** — Arquivos não baixados são catalogados em `failed_downloads.txt` com o motivo
- **Reexecução segura** — Arquivos já existentes são ignorados (skip), permitindo retomar backups interrompidos
- **Sanitização de nomes** — Remove caracteres inválidos para Windows e limita tamanho dos nomes de arquivos/pastas

---

## Estrutura do Backup

```
Backup_Classroom/
├── Nome da Turma/
│   ├── Materiais/
│   │   ├── Título do Tópico/
│   │   │   ├── arquivo.pdf
│   │   │   ├── youtube_links.txt
│   │   │   └── google_forms.txt
│   │   └── ...
│   ├── Tarefas/
│   │   ├── Título da Tarefa/
│   │   │   └── ...
│   │   └── ...
│   └── Avisos/
│       └── timestamp_texto/
│           └── ...
├── _GoogleDrive_Full/
│   └── (toda a estrutura de pastas do seu Google Drive)
└── ...
```

---

## Pré-requisitos

- **Python 3.9 ou superior**
- Uma conta Google com permissão de acesso ao Google Classroom e Google Drive
- Acesso ao [Google Cloud Console](https://console.cloud.google.com/)

---

## Configuração

### 1. Clonar o repositório

```bash
git clone https://github.com/seu-usuario/google-classroom-backup.git
cd google-classroom-backup
```

### 2. Instalar as dependências

```bash
pip install -r requirements.txt
```

### 3. Criar credenciais no Google Cloud Console

1. Acesse o [Google Cloud Console](https://console.cloud.google.com/)
2. Crie um novo projeto ou selecione um existente
3. Navegue até **APIs e Serviços > Biblioteca**
4. Ative as seguintes APIs:
   - Google Classroom API
   - Google Drive API
5. Navegue até **APIs e Serviços > Credenciais**
6. Clique em **Criar Credenciais > ID do cliente OAuth**
7. Escolha **Aplicativo para desktop**
8. Faça o download do arquivo JSON e renomeie para **`credentials.json`**
9. Coloque o arquivo na raiz do projeto

> Para um passo a passo detalhado com imagens, consulte o [guia oficial da Google](https://support.google.com/cloud/answer/6158849).

### 4. Executar o backup

```bash
python backup_classroom.py
```

Na primeira execução, seu navegador será aberto para autenticação com a conta Google. Após autorizar, um token será salvo em `token.json` para execuções futuras sem nova autenticação.

---

## Arquivos importantes

| Arquivo | Finalidade |
|---|---|
| `backup_classroom.py` | Script principal de backup |
| `test_backup_classroom.py` | Testes unitários e de integração |
| `credentials.json` | Credenciais OAuth do Google Cloud (não compartilhe) |
| `token.json` | Token de autenticação gerado na primeira execução (não compartilhe) |
| `requirements.txt` | Dependências do projeto |
| `backup_log.txt` | Log detalhado da execução com timestamps |
| `failed_downloads.txt` | Lista de arquivos que não puderam ser baixados e o motivo |
| `.gitignore` | Arquivos ignorados pelo Git |

---

## Requisitos (requirements.txt)

```
google-auth
google-auth-oauthlib
google-auth-httplib2
google-api-python-client
requests
beautifulsoup4
```

---

## Como funciona

### Fluxo de execução

1. O script autentica via OAuth 2.0 (Desktop) nas APIs do Google
2. Lista todas as turmas (ativas e arquivadas)
3. Para cada turma, busca:
   - **Materiais de curso** → arquivos, links, YouTube e Forms são processados
   - **Tarefas** → o mesmo tratamento de anexos
   - **Avisos do mural** → anexos são baixados e organizados por data
4. Varre todo o Google Drive do usuário e baixa os arquivos mantendo a estrutura de pastas
5. Durante todo o processo, links externos são resolvidos recursativamente:
   - Páginas HTML com meta refresh ou JavaScript redirect são seguidas automaticamente
   - PDFs, imagens, Office e outros binários são baixados diretamente
   - YouTube e Google Forms geram atalhos em arquivos de texto
6. Ao final, um relatório de falhas é gerado em `failed_downloads.txt`

### Tratamento de links externos

O script é capaz de atravessar páginas de redirecionamento para encontrar o arquivo real:
- Meta tags `<meta http-equiv="refresh">`
- JavaScript `window.location.href`
- Links de download em portais educacionais
- Páginas que exigem login (com suporte a cookies)

### Google Docs, Sheets e Slides

Arquivos nativos do Google (Docs, Sheets, Slides) são exportados automaticamente para formatos do Microsoft Office (`.docx`, `.xlsx`, `.pptx`). Outros tipos de arquivo do Google (Drawings, Forms, etc.) são exportados como PDF.

---

## Executando os testes

```bash
python test_backup_classroom.py
```

Os testes cobrem:
- Sanitização de nomes de arquivo
- Extração de links de páginas HTML
- Parse de cookies no formato texto e JSON
- Comportamento do fluxo principal sem credenciais

---

## Solução de problemas

### "credentials.json não encontrado"
Coloque o arquivo de credenciais OAuth baixado do Google Cloud Console na raiz do projeto.

### "Token expirado"
Exclua o arquivo `token.json` e execute o script novamente. Uma nova autenticação será solicitada.

### "File not found (404)" no Google Drive
O arquivo foi removido do Drive ou você perdeu acesso a ele. Consulte `failed_downloads.txt` para a lista completa.

### Links de portais externos não baixam
Alguns portais (Moodle, AVA, ResearchGate) exigem login. Use o suporte a cookies fornecido pelo script ou baixe manualmente.

### Erro de SSL/Certificado
Alguns sites usam certificados autoassinados. Se precisar contornar, você pode configurar o ambiente para ignorar verificação SSL (não recomendado em produção).

---

## Limitações conhecidas

- Arquivos grandes (>100 MB) podem exceder o timeout padrão de 30 segundos para links externos
- Google Workspace for Education pode ter restrições de acesso a arquivos de alunos
- A exportação de Google Drawings e Google Sites não é suportada pela API
- Links do Google Forms exigem autenticação adicional na conta Google

---

## Licença

Este projeto está licenciado sob a licença MIT. Consulte o arquivo `LICENSE` para mais informações.

---

<p align="center">
  Feito para educadores que valorizam seus materiais.
</p>
