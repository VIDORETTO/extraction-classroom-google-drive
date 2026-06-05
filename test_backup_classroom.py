import sys
import os
import requests

# Ensure we can import from backup_classroom
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import backup_classroom

def test_sanitize_filename():
    print("Testando sanitize_filename...")
    inputs = {
        "Matemática 101/2026: Algebra": "Matemática 1012026 Algebra",
        "Invalid|chars?*<>": "Invalidchars",
        "a" * 150: "a" * 100
    }
    for inp, expected in inputs.items():
        res = backup_classroom.sanitize_filename(inp)
        assert res == expected, f"Esperava '{expected}', mas obteve '{res}'"
    print("  sanitize_filename OK!")

def test_extract_link_from_html():
    print("Testando extract_link_from_html...")
    
    # 1. Meta refresh
    meta_html = """
    <html>
      <head>
        <meta http-equiv="refresh" content="5; url=https://portal.faculdade.edu/file.pdf">
      </head>
    </html>
    """
    url = backup_classroom.extract_link_from_html(meta_html, "https://classroom.google.com")
    assert url == "https://portal.faculdade.edu/file.pdf", f"Esperava https://portal.faculdade.edu/file.pdf, obteve {url}"
    
    # 2. JS location
    js_html = """
    <html>
      <script>
        window.location.href = '/download/file.pptx';
      </script>
    </html>
    """
    url2 = backup_classroom.extract_link_from_html(js_html, "https://portal.faculdade.edu/home")
    assert url2 == "https://portal.faculdade.edu/download/file.pptx", f"Esperava https://portal.faculdade.edu/download/file.pptx, obteve {url2}"
    
    # 3. Standard links
    link_html = """
    <html>
      <body>
        <a href="https://other.site/login">Login here</a>
        <a href="/real_download.docx">Clique aqui para baixar o arquivo</a>
      </body>
    </html>
    """
    url3 = backup_classroom.extract_link_from_html(link_html, "https://portal.faculdade.edu/home")
    assert url3 == "https://portal.faculdade.edu/real_download.docx", f"Esperava https://portal.faculdade.edu/real_download.docx, obteve {url3}"
    
    print("  extract_link_from_html OK!")

def test_parse_and_apply_cookies():
    print("Testando parse_and_apply_cookies...")
    session = requests.Session()
    target_url = "https://portal.faculdade.edu/files/test.pdf"
    
    # Text format
    cookie_str = "JSESSIONID=abcdef123456; moodle_session=xyz987"
    success = backup_classroom.parse_and_apply_cookies(session, cookie_str, target_url)
    assert success
    cookies = session.cookies.get_dict(domain="portal.faculdade.edu")
    assert cookies.get("JSESSIONID") == "abcdef123456"
    assert cookies.get("moodle_session") == "xyz987"
    
    # JSON array format
    cookie_json_arr = '[{"name": "token", "value": "mytoken123", "domain": "portal.faculdade.edu"}]'
    success_json = backup_classroom.parse_and_apply_cookies(session, cookie_json_arr, target_url)
    assert success_json
    cookies = session.cookies.get_dict(domain="portal.faculdade.edu")
    assert cookies.get("token") == "mytoken123"
    
    print("  parse_and_apply_cookies OK!")

def test_dry_run_main():
    print("Testando comportamento do main sem credentials.json...")
    # Should print error/warning message and exit gracefully without raising exception
    try:
        backup_classroom.main()
        print("  main executado com sucesso (tratou credentials.json ausente).")
    except Exception as e:
        print(f"  [FALHA] main quebrou com exceção: {e}")
        sys.exit(1)

if __name__ == '__main__':
    print("Executando testes unitários e de integração locais...")
    test_sanitize_filename()
    test_extract_link_from_html()
    test_parse_and_apply_cookies()
    test_dry_run_main()
    print("Todos os testes locais passaram com sucesso!")
