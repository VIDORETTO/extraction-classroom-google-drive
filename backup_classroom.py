import os
os.environ['OAUTHLIB_RELAX_TOKEN_SCOPE'] = '1'
import io
import re
import json
import sys
import datetime
import urllib.parse
import requests
from bs4 import BeautifulSoup
from functools import wraps

# Fix Windows console encoding + auto-flush for real-time feedback
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace', line_buffering=True)
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace', line_buffering=True)

# Global log file - everything is logged here
LOG_FILE = "backup_log.txt"

def log(msg=""):
    timestamp = datetime.datetime.now().strftime("%H:%M:%S")
    full = f"[{timestamp}] {msg}"
    print(full, flush=True)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(full + "\n")
    except Exception:
        pass

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaIoBaseDownload

# Scopes needed for Google Classroom and Google Drive APIs
SCOPES = [
    'https://www.googleapis.com/auth/classroom.courses.readonly',
    'https://www.googleapis.com/auth/classroom.courseworkmaterials.readonly',
    'https://www.googleapis.com/auth/classroom.coursework.me.readonly',
    'https://www.googleapis.com/auth/classroom.announcements.readonly',
    'https://www.googleapis.com/auth/drive.readonly'
]

# Helper to paginate through all results of a Google API list call
def list_all_paginated(service_call):
    all_items = []
    page_token = None
    key = None
    while True:
        kwargs = {}
        if page_token:
            kwargs['pageToken'] = page_token
        result = service_call(**kwargs).execute()
        if not key:
            for k in result.keys():
                if k != 'nextPageToken':
                    key = k
                    break
        if key and key in result:
            all_items.extend(result[key])
        page_token = result.get('nextPageToken')
        if not page_token:
            break
    return all_items

# Sanitizes folder and file names for Windows filesystem safety
def sanitize_filename(name):
    # Replace all newlines and multiple spaces with a single space
    name = re.sub(r'\s+', " ", name)
    name = re.sub(r'[\\/*?:"<>|]', "", name)
    name = name.strip()
    if len(name) > 100:
        name = name[:100].strip()
    return name or "unnamed"

# Guess file extension based on response Content-Type
def guess_extension_from_content_type(content_type):
    content_type = content_type.lower()
    if 'application/pdf' in content_type:
        return '.pdf'
    elif 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' in content_type or 'msword' in content_type:
        return '.docx'
    elif 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' in content_type or 'excel' in content_type or 'vnd.ms-excel' in content_type:
        return '.xlsx'
    elif 'application/vnd.openxmlformats-officedocument.presentationml.presentation' in content_type or 'powerpoint' in content_type or 'vnd.ms-powerpoint' in content_type:
        return '.pptx'
    elif 'image/png' in content_type:
        return '.png'
    elif 'image/jpeg' in content_type:
        return '.jpg'
    elif 'application/zip' in content_type:
        return '.zip'
    return ''

# Extracts filename from HTTP response header (Content-Disposition) or the fallback URL
def get_filename_from_response(response, fallback_url):
    cd = response.headers.get('content-disposition')
    if cd:
        filenames = re.findall(r'filename\*?=(?:utf-8\'\')?["\']?([^"\';\n]+)["\']?', cd, re.IGNORECASE)
        if filenames:
            name = urllib.parse.unquote(filenames[0])
            return sanitize_filename(name)
            
    parsed_url = urllib.parse.urlparse(fallback_url)
    path = parsed_url.path
    if path:
        name = os.path.basename(path)
        if name:
            return sanitize_filename(urllib.parse.unquote(name))
            
    return "downloaded_file"

# Logs errors or failed downloads to a central log file
def log_failure(item_name, reason):
    with open("failed_downloads.txt", "a", encoding='utf-8') as f:
        f.write(f"Item: {item_name}\nMotivo: {reason}\n{'-'*40}\n")

# Saves external links/shortcuts to text files in the destination folder
def save_shortcut_link(dest_dir, title, url, filename):
    os.makedirs(dest_dir, exist_ok=True)
    file_path = os.path.join(dest_dir, filename)
    with open(file_path, 'a', encoding='utf-8') as f:
        f.write(f"Título: {title}\nURL: {url}\n\n")
    log(f"  [Atalho] Link salvo em {filename}: '{title}' -> {url}")

# Flexible cookie parser that handles raw Cookie header string or JSON arrays/dictionaries
def parse_and_apply_cookies(session, cookie_str, url):
    parsed_url = urllib.parse.urlparse(url)
    domain = parsed_url.netloc
    
    # Remove 'Cookie: ' prefix if present
    if cookie_str.lower().startswith("cookie:"):
        cookie_str = cookie_str[7:].strip()
        
    # Check if input is JSON format (from typical cookie exporters)
    try:
        cookies_json = json.loads(cookie_str)
        if isinstance(cookies_json, dict):
            for k, v in cookies_json.items():
                session.cookies.set(k, v, domain=domain)
            return True
        elif isinstance(cookies_json, list):
            for c in cookies_json:
                name = c.get('name')
                value = c.get('value')
                c_domain = c.get('domain', domain)
                if name and value:
                    session.cookies.set(name, value, domain=c_domain)
            return True
    except json.JSONDecodeError:
        pass
        
    # Standard format: key1=val1; key2=val2
    added = False
    for cookie in cookie_str.split(';'):
        if '=' in cookie:
            parts = cookie.strip().split('=', 1)
            if len(parts) == 2:
                name, val = parts
                session.cookies.set(name.strip(), val.strip(), domain=domain)
                added = True
    return added

# Prompts the user to supply cookies for an external portal
def ask_user_for_cookies(session, domain, url):
    log(f"  [Skip] Autenticação externa necessária para '{domain}'. Pulando link (sem cookies disponíveis).")
    log_failure(url, f"Autenticação externa exigida pelo portal {domain}")
    return False

# Authenticates with Google APIs using Desktop OAuth flow
def authenticate_google():
    creds = None
    if os.path.exists('token.json'):
        creds = Credentials.from_authorized_user_file('token.json', SCOPES)
        
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception:
                creds = None
        if not creds:
            if not os.path.exists('credentials.json'):
                log("\n[ERRO CRÍTICO] Arquivo 'credentials.json' não encontrado na raiz!")
                log("Por favor, crie suas credenciais no Google Cloud Console e coloque o arquivo aqui.")
                return None
            
            # Monkeypatch webbrowser to force Google Chrome on Windows if installed.
            import webbrowser
            chrome_paths = [
                r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe")
            ]
            chrome_path = None
            for path in chrome_paths:
                if os.path.exists(path):
                    chrome_path = path
                    break

            original_open = webbrowser.open
            
            def custom_open(url, new=0, autoraise=True):
                if chrome_path:
                    try:
                        return webbrowser.get('chrome').open(url, new=new, autoraise=autoraise)
                    except Exception:
                        pass
                return original_open(url, new=new, autoraise=autoraise)
                
            if chrome_path:
                try:
                    webbrowser.register('chrome', None, webbrowser.BackgroundBrowser(chrome_path))
                    log("[INFO] Forçando a abertura do link de login no Google Chrome...")
                except Exception as e:
                    log(f"[AVISO] Não foi possível registrar o Google Chrome: {e}")
                    
            webbrowser.open = custom_open

            flow = InstalledAppFlow.from_client_secrets_file('credentials.json', SCOPES)
            creds = flow.run_local_server(port=0)
            
        with open('token.json', 'w') as token:
            token.write(creds.to_json())
    return creds

# Parses HTML DOM using BeautifulSoup to extract redirects or download links
def extract_link_from_html(html_content, base_url):
    soup = BeautifulSoup(html_content, 'html.parser')
    
    # 1. Meta refresh tag redirect
    meta = soup.find('meta', attrs={'http-equiv': lambda v: v and v.lower() == 'refresh'})
    if meta and meta.get('content'):
        content = meta['content']
        parts = content.split(';')
        for part in parts:
            if part.strip().lower().startswith('url='):
                redirect_url = part.strip()[4:].strip('\'"')
                return urllib.parse.urljoin(base_url, redirect_url)
                
    # 2. Javascript location redirects (assignment or method call)
    patterns = [
        re.compile(r'(?:window\.)?location(?:\.href)?\s*=\s*["\']([^"\']+)["\']'),
        re.compile(r'(?:window\.)?location\.(?:replace|assign)\s*\(\s*["\']([^"\']+)["\']\s*\)')
    ]
    for script in soup.find_all('script'):
        if script.string:
            for pattern in patterns:
                match = pattern.search(script.string)
                if match:
                    return urllib.parse.urljoin(base_url, match.group(1))
                
    # 3. Look for primary download link/button
    links = []
    for a in soup.find_all('a', href=True):
        href = a['href']
        text = a.text.lower()
        full_url = urllib.parse.urljoin(base_url, href)
        if "google.com" in full_url or "javascript:void" in href or href.startswith('#'):
            continue
        if any(kw in text for kw in ['download', 'baixar', 'clique', 'aqui', 'visualizar', 'acessar', 'arquivo', 'here', 'click']):
            links.insert(0, full_url)
        else:
            links.append(full_url)
            
    if links:
        return links[0]
        
    return None

# Downloads a URL and handles redirects, login gates, and downloads recursively
def download_and_resolve_url(url, dest_dir, session, depth=0, fallback_title="arquivo_link"):
    if depth > 5:
        log(f"  [Aviso] Limite de redirecionamentos (depth={depth}) atingido para: {url}")
        log_failure(url, "Limite de profundidade de redirecionamento excedido.")
        return None
        
    try:
        response = session.get(url, stream=True, timeout=30)
        final_url = response.url
        parsed_final = urllib.parse.urlparse(final_url)
        
        is_login = False
        if response.status_code in [401, 403]:
            is_login = True
        elif "login" in final_url.lower() or "auth" in final_url.lower() or "signin" in final_url.lower():
            is_login = True
            
        content_type = response.headers.get('content-type', '').lower()
        is_html = 'text/html' in content_type
        
        if is_html and not is_login:
            # Check content for form fields that indicate login page
            html_text = response.text
            if 'type="password"' in html_text or 'type=\'password\'' in html_text or 'name="password"' in html_text:
                is_login = True
                
        if is_login:
            domain = parsed_final.netloc
            if ask_user_for_cookies(session, domain, final_url):
                return download_and_resolve_url(url, dest_dir, session, depth + 1, fallback_title)
            else:
                log(f"  [Erro] Login necessário e sem cookies para a URL: {final_url}")
                log_failure(url, f"Autenticação exigida pelo portal {domain} (URL final: {final_url})")
                return None
                
        if response.status_code != 200:
            log(f"  [Erro] Status {response.status_code} ao acessar: {url}")
            log_failure(url, f"Status code HTTP {response.status_code}")
            return None
            
        if is_html:
            html_text = response.text
            redirect_url = extract_link_from_html(html_text, final_url)
            if redirect_url and redirect_url != url:
                log(f"  [HTML Redirecionamento] Seguindo link encontrado: {redirect_url}")
                return download_and_resolve_url(redirect_url, dest_dir, session, depth + 1, fallback_title)
            else:
                # Save static HTML as it doesn't contain links or redirects
                name = get_filename_from_response(response, final_url)
                if not name.lower().endswith('.html') and not name.lower().endswith('.htm'):
                    name += '.html'
                dest_path = os.path.join(dest_dir, name)
                
                with open(dest_path, 'w', encoding='utf-8', errors='ignore') as f:
                    f.write(html_text)
                log(f"  [Salvo] HTML estático: {name}")
                return dest_path
        else:
            # Regular file download
            name = get_filename_from_response(response, final_url)
            if name == "downloaded_file" and fallback_title:
                name = sanitize_filename(fallback_title)
                ext = guess_extension_from_content_type(content_type)
                if ext and not name.lower().endswith(ext):
                    name += ext
                    
            dest_path = os.path.join(dest_dir, name)
            log(f"  Baixando arquivo binário: {name}...")
            with open(dest_path, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
            log(f"  [Sucesso] Salvo em: {dest_path}")
            return dest_path
            
    except requests.exceptions.RequestException as re:
        log(f"  [Erro de Rede] Falha ao acessar URL {url}: {re}")
        log_failure(url, f"Erro de rede: {re}")
        return None
    except Exception as e:
        log(f"  [Erro Inesperado] Falha ao baixar URL {url}: {e}")
        log_failure(url, f"Erro inesperado: {e}")
        return None

# Downloads a file from Google Drive and exports Google Docs/Sheets/Slides formats
def download_drive_file(drive_service, file_id, title, dest_dir):
    try:
        file_metadata = drive_service.files().get(fileId=file_id, fields='name, mimeType').execute()
        mime_type = file_metadata.get('mimeType')
        name = file_metadata.get('name', title)
        name = sanitize_filename(name)
        
        # Check if Google Doc, Sheet, or Slides
        if mime_type.startswith('application/vnd.google-apps.'):
            export_mime_type = None
            ext = ""
            if mime_type == 'application/vnd.google-apps.document':
                export_mime_type = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
                ext = ".docx"
            elif mime_type == 'application/vnd.google-apps.spreadsheet':
                export_mime_type = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
                ext = ".xlsx"
            elif mime_type == 'application/vnd.google-apps.presentation':
                export_mime_type = 'application/vnd.openxmlformats-officedocument.presentationml.presentation'
                ext = ".pptx"
            else:
                export_mime_type = 'application/pdf'
                ext = ".pdf"
                
            if not name.lower().endswith(ext):
                name += ext
                
            dest_path = os.path.join(dest_dir, name)
            if os.path.exists(dest_path):
                log(f"  [Skip] Já existe: {name}")
                return dest_path
            request = drive_service.files().export_media(fileId=file_id, mimeType=export_mime_type)
        else:
            dest_path = os.path.join(dest_dir, name)
            if os.path.exists(dest_path):
                log(f"  [Skip] Já existe: {name}")
                return dest_path
            request = drive_service.files().get_media(fileId=file_id)
            
        log(f"  Baixando do Google Drive: {name}...")
        fh = io.BytesIO()
        downloader = MediaIoBaseDownload(fh, request)
        done = False
        while not done:
            status, done = downloader.next_chunk()
            
        with open(dest_path, 'wb') as f:
            f.write(fh.getvalue())
            
        log(f"  [Sucesso] Arquivo do Drive salvo em: {dest_path}")
        return dest_path
        
    except HttpError as error:
        log(f"  [Erro API Drive] Falha ao baixar '{title}' (ID: {file_id}): {error}")
        log_failure(f"Drive File ID {file_id} ({title})", f"Erro Google API: {error.resp.status} - {error.content}")
        return None
    except Exception as e:
        log(f"  [Erro Inesperado Drive] Falha ao baixar '{title}': {e}")
        log_failure(f"Drive File ID {file_id} ({title})", f"Erro: {e}")
        return None

# Resolves HTML files saved on disk by extracting and downloading their redirection targets
def resolve_html_file_on_disk(file_path, session):
    try:
        if not os.path.exists(file_path):
            return
            
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()
            
        # Quick validation that this is indeed HTML
        if not any(tag in content.lower() for tag in ["<html", "<doctype html", "<script", "<meta"]):
            return
            
        base_dir = os.path.dirname(file_path)
        redirect_url = extract_link_from_html(content, "")
        if redirect_url:
            log(f"  [Resolução HTML] O arquivo '{os.path.basename(file_path)}' é um atalho. Resolvendo link: {redirect_url}")
            new_path = download_and_resolve_url(redirect_url, base_dir, session, depth=1)
            if new_path:
                os.remove(file_path)
                log(f"  [Limpeza] Removido arquivo de redirecionamento temporário: {os.path.basename(file_path)}")
    except Exception as e:
        log(f"  [Erro Resolvendo HTML Local] Falha ao ler ou converter '{file_path}': {e}")

# Processes list of attachments (materials) from a coursework, coursework material, or announcement
def process_materials(materials, dest_dir, drive_service, session):
    if not materials:
        return
        
    os.makedirs(dest_dir, exist_ok=True)
    
    for mat in materials:
        if 'driveFile' in mat:
            drive_info = mat['driveFile']['driveFile']
            file_id = drive_info['id']
            title = drive_info.get('title', 'Arquivo Google Drive')
            dest_path = download_drive_file(drive_service, file_id, title, dest_dir)
            if dest_path and (dest_path.lower().endswith('.html') or dest_path.lower().endswith('.htm')):
                # Check for redirects in downloaded HTML from Drive
                resolve_html_file_on_disk(dest_path, session)
                
        elif 'link' in mat:
            link_info = mat['link']
            url = link_info['url']
            title = link_info.get('title', 'Link Externo')
            log(f"  Processando link externo: '{title}' ({url})...")
            download_and_resolve_url(url, dest_dir, session, fallback_title=title)
            
        elif 'youtubeVideo' in mat:
            yt_info = mat['youtubeVideo']
            url = yt_info.get('alternateLink') or f"https://www.youtube.com/watch?v={yt_info['id']}"
            title = yt_info.get('title', 'Video YouTube')
            save_shortcut_link(dest_dir, title, url, "youtube_links.txt")
            
        elif 'form' in mat:
            form_info = mat['form']
            url = form_info.get('formUrl') or "https://docs.google.com/forms"
            title = form_info.get('title', 'Formulario Google')
            save_shortcut_link(dest_dir, title, url, "google_forms.txt")

# Backup all files from Google Drive, organized by folder structure
def backup_all_drive_files(drive_service, base_dir):
    log("\n" + "="*50)
    log("BUSCANDO TODOS OS ARQUIVOS DO GOOGLE DRIVE")
    log("="*50)
    
    drive_dir = os.path.join(base_dir, "_GoogleDrive_Full")
    os.makedirs(drive_dir, exist_ok=True)

    # Build a cache of folder id -> path
    folder_cache = {}

    def get_folder_path(folder_id):
        if folder_id in folder_cache:
            return folder_cache[folder_id]
        try:
            parts = []
            current = folder_id
            while current:
                if current in folder_cache:
                    parts.insert(0, folder_cache[current])
                    break
                try:
                    f = drive_service.files().get(fileId=current, fields='id,name,parents').execute()
                    p = f.get('parents', [])
                    folder_name = sanitize_filename(f.get('name', 'unknown'))
                    parts.insert(0, folder_name)
                    if p:
                        current = p[0]
                    else:
                        # Root reached, cache it
                        full_path = os.path.join(drive_dir, *parts)
                        temp_current = folder_id
                        temp_parts = parts[:]
                        while temp_current:
                            folder_cache[temp_current] = os.path.join(drive_dir, *temp_parts)
                            if len(temp_parts) > 1:
                                temp_parts.pop(0)
                            temp_current = None
                        return full_path
                except HttpError:
                    parts.insert(0, "unknown_folder")
                    break
            full_path = os.path.join(drive_dir, *parts)
            folder_cache[folder_id] = full_path
            return full_path
        except Exception as e:
            log(f"  [Erro] Resolvendo path da pasta {folder_id}: {e}")
            return os.path.join(drive_dir, "unknown_folder")

    # List all files/folders in Drive (excluding trashed)
    try:
        log("  Listando todos os arquivos do Drive (isso pode levar alguns segundos)...")
        all_files = list_all_paginated(
            lambda **kw: drive_service.files().list(
                q="trashed=false",
                fields="nextPageToken, files(id, name, mimeType, parents, size, createdTime, modifiedTime)",
                orderBy="folder,name",
                pageSize=1000,
                **kw
            )
        )
        log(f"  Total de itens no Drive: {len(all_files)}")

        folders = [f for f in all_files if f.get('mimeType') == 'application/vnd.google-apps.folder']
        files = [f for f in all_files if f.get('mimeType') != 'application/vnd.google-apps.folder']
        
        # Pre-cache folder paths
        for f in folders:
            get_folder_path(f['id'])
        # Also cache for parents of files
        for f in files:
            parents = f.get('parents', [])
            if parents:
                get_folder_path(parents[0])

        for f in files:
            name = sanitize_filename(f.get('name', 'unnamed_file'))
            file_id = f['id']
            mime_type = f.get('mimeType', '')
            
            parents = f.get('parents', [])
            if parents:
                dest_dir = get_folder_path(parents[0])
            else:
                dest_dir = drive_dir

            os.makedirs(dest_dir, exist_ok=True)

            # Check if file already exists
            dest_path = None
            if mime_type.startswith('application/vnd.google-apps.'):
                export_mime = None
                ext = ""
                if mime_type == 'application/vnd.google-apps.document':
                    export_mime = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
                    ext = ".docx"
                elif mime_type == 'application/vnd.google-apps.spreadsheet':
                    export_mime = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
                    ext = ".xlsx"
                elif mime_type == 'application/vnd.google-apps.presentation':
                    export_mime = 'application/vnd.openxmlformats-officedocument.presentationml.presentation'
                    ext = ".pptx"
                else:
                    export_mime = 'application/pdf'
                    ext = ".pdf"
                if not name.lower().endswith(ext):
                    name += ext
                dest_path = os.path.join(dest_dir, name)
                if os.path.exists(dest_path):
                    log(f"  [Skip] Já existe: {name}")
                    continue
                try:
                    log(f"  Exportando Google Doc: {name}...")
                    request = drive_service.files().export_media(fileId=file_id, mimeType=export_mime)
                    fh = io.BytesIO()
                    downloader = MediaIoBaseDownload(fh, request)
                    done = False
                    while not done:
                        status, done = downloader.next_chunk()
                    with open(dest_path, 'wb') as f:
                        f.write(fh.getvalue())
                    log(f"  [Sucesso] {name}")
                except HttpError as e:
                    log(f"  [Erro] Exportando '{name}': {e}")
                    log_failure(f"Drive File {file_id} ({name})", f"Erro export: {e}")
            else:
                dest_path = os.path.join(dest_dir, name)
                if os.path.exists(dest_path):
                    log(f"  [Skip] Já existe: {name}")
                    continue
                try:
                    log(f"  Baixando: {name}...")
                    request = drive_service.files().get_media(fileId=file_id)
                    fh = io.BytesIO()
                    downloader = MediaIoBaseDownload(fh, request)
                    done = False
                    while not done:
                        status, done = downloader.next_chunk()
                    with open(dest_path, 'wb') as f:
                        f.write(fh.getvalue())
                    log(f"  [Sucesso] {name}")
                except HttpError as e:
                    log(f"  [Erro] Baixando '{name}': {e}")
                    log_failure(f"Drive File {file_id} ({name})", f"Erro download: {e}")

    except HttpError as e:
        log(f"  [Erro API Drive] Falha ao listar arquivos do Drive: {e}")
        log_failure("Listar Drive Completo", f"Erro API: {e}")

def main():
    # Initialize log files
    if os.path.exists(LOG_FILE):
        os.remove(LOG_FILE)
    if os.path.exists("failed_downloads.txt"):
        os.remove("failed_downloads.txt")

    log("="*60)
    log("INICIANDO BACKUP DO GOOGLE CLASSROOM E DRIVE COMPLETO")
    log(f"Data/Hora: {datetime.datetime.now().strftime('%d/%m/%Y %H:%M:%S')}")
    log("="*60)
    log(f"Log sendo salvo em: {os.path.abspath(LOG_FILE)}")
        
    creds = authenticate_google()
    if not creds:
        log("[AVISO] Autenticação do Google falhou ou 'credentials.json' está ausente.")
        log("Certifique-se de configurar as credenciais antes de prosseguir.")
        return
        
    classroom_service = build('classroom', 'v1', credentials=creds)
    drive_service = build('drive', 'v3', credentials=creds)
    
    session = requests.Session()
    session.headers.update({
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
    })
    
    try:
        log("\nBuscando turmas (ativas e arquivadas)...")
        courses = list_all_paginated(
            lambda **kw: classroom_service.courses().list(courseStates=['ACTIVE', 'ARCHIVED'], **kw)
        )
        
        if not courses:
            log("Nenhuma turma encontrada.")
            return
            
        log(f"Total de turmas encontradas: {len(courses)}")
        
        backup_dir = "Backup_Classroom"
        os.makedirs(backup_dir, exist_ok=True)
        
        for course in courses:
            course_id = course['id']
            course_name = course['name']
            course_state = course.get('courseState', 'ACTIVE')
            
            log(f"\n" + "-"*50)
            log(f"Turma: {course_name} [Status: {course_state}] (ID: {course_id})")
            log("-"*50)
            
            sanitized_course_name = sanitize_filename(course_name)
            course_path = os.path.join(backup_dir, sanitized_course_name)
            
            # --- 1. MATERIAIS DE CURSO (CourseWorkMaterials) ---
            log("\n  >> Buscando Materiais de Estudo...")
            try:
                materials_list = list_all_paginated(
                    lambda **kw: classroom_service.courses().courseWorkMaterials().list(courseId=course_id, **kw)
                )
                log(f"  Total de tópicos de materiais encontrados: {len(materials_list)}")
                for material in materials_list:
                    mat_title = material.get('title', f"Material_{material['id']}")
                    log(f"\n  Processando Material: '{mat_title}'")
                    mat_dir = os.path.join(course_path, "Materiais", sanitize_filename(mat_title))
                    process_materials(material.get('materials', []), mat_dir, drive_service, session)
            except HttpError as e:
                log(f"  Erro ao listar materiais da turma: {e}")
                log_failure(f"Listar Materiais - Turma {course_name}", f"Erro API: {e}")
                
            # --- 2. TAREFAS / TRABALHOS (CourseWork) ---
            log("\n  >> Buscando Tarefas e Atividades...")
            try:
                coursework_list = list_all_paginated(
                    lambda **kw: classroom_service.courses().courseWork().list(courseId=course_id, **kw)
                )
                log(f"  Total de tarefas encontradas: {len(coursework_list)}")
                for cw in coursework_list:
                    cw_title = cw.get('title', f"Tarefa_{cw['id']}")
                    log(f"\n  Processando Tarefa: '{cw_title}'")
                    cw_dir = os.path.join(course_path, "Tarefas", sanitize_filename(cw_title))
                    process_materials(cw.get('materials', []), cw_dir, drive_service, session)
            except HttpError as e:
                log(f"  Erro ao listar tarefas da turma: {e}")
                log_failure(f"Listar Tarefas - Turma {course_name}", f"Erro API: {e}")
                
            # --- 3. AVISOS DO MURAL (Announcements) ---
            log("\n  >> Buscando Avisos do Mural...")
            try:
                announcements_list = list_all_paginated(
                    lambda **kw: classroom_service.courses().announcements().list(courseId=course_id, **kw)
                )
                log(f"  Total de avisos encontrados: {len(announcements_list)}")
                for ann in announcements_list:
                    text = ann.get('text', '')
                    creation_time = ann.get('creationTime', '').replace(':', '-')
                    snippet = sanitize_filename(text[:30]) or "Sem_Texto"
                    ann_title = f"{creation_time}_{snippet}"
                    
                    if ann.get('materials'):
                        log(f"\n  Processando Anexo do Mural: '{snippet}...'")
                        ann_dir = os.path.join(course_path, "Avisos", ann_title)
                        process_materials(ann['materials'], ann_dir, drive_service, session)
            except HttpError as e:
                log(f"  Erro ao listar avisos da turma: {e}")
                log_failure(f"Listar Avisos - Turma {course_name}", f"Erro API: {e}")
        
        # --- 4. DRIVE COMPLETO (todos os arquivos) ---
        backup_all_drive_files(drive_service, backup_dir)
                
        log("\n" + "="*60)
        log("BACKUP COMPLETO CONCLUÍDO!")
        log("Se houveram falhas, verifique o arquivo 'failed_downloads.txt' na raiz.")
        log("="*60)
        
    except HttpError as e:
        log(f"Erro geral na API do Google Classroom: {e}")
    except Exception as e:
        log(f"Erro inesperado no fluxo principal: {e}")

if __name__ == '__main__':
    log("=== INICIANDO SCRIPT ===")
    log(f"Python {sys.version}")
    log(f"Arquivo: {os.path.abspath(__file__)}")
    log(f"Diretório: {os.getcwd()}")
    log("Verificando token de autenticação...")
    if os.path.exists('token.json'):
        log("  token.json encontrado")
    if os.path.exists('credentials.json'):
        log("  credentials.json encontrado")
    try:
        main()
    except Exception as e:
        log(f"[FATAL] Exceção não tratada: {e}")
        import traceback
        traceback.print_exc()
