"""Validação local opcional com AppGenesis real e PostgreSQL descartável."""
from concurrent.futures import ThreadPoolExecutor
import os
from urllib.parse import urlsplit
from uuid import uuid4

import pytest

# O cliente HTTP só é necessário quando os testes reais locais são ativados.
if os.getenv("ADAM_LIVE_URL"):
    import requests


@pytest.fixture
def live_session():
    url = os.getenv("ADAM_LIVE_URL")
    if not url:
        pytest.skip("ADAM_LIVE_URL deve apontar para o AppGenesis descartável local.")
    assert urlsplit(url).hostname == "127.0.0.1" and urlsplit(url).port == 18061
    session = requests.Session()
    session.trust_env = False
    response = session.post(url + "/login",
                            data={"email":os.environ["ADAM_LIVE_EMAIL"], "password":os.environ["ADAM_LIVE_PASSWORD"]},
                            headers={"Origin":url}, timeout=90, allow_redirects=False)
    assert response.status_code in {302, 303}
    assert response.headers["location"].startswith("/users/new")
    yield url, session
    session.close()


def test_authenticated_local_workflow(live_session):
    url, session = live_session

    def post(path, data, client=None):
        response = (client or session).post(url+"/api/adam/"+path, json=data, headers={"Origin":url}, timeout=90)
        assert response.status_code == 200, (path, response.status_code)
        return response.json()

    status = session.get(url+"/api/adam/status", timeout=90).json()
    assert status["can_administer"]
    assert post("settings", {"enabled":True,"execution":True,"preventive":True})["state"] == "VALIDADO"
    status = session.get(url+"/api/adam/status", timeout=90).json()
    assert status["available"]
    name = "Adam teste " + uuid4().hex[:8]
    plan = post("ask", {"capability":"department.create","params":{"name":name}})
    assert plan["state"] == "AGUARDANDO_CONFIRMACAO", plan
    nonce = plan["confirmation"]

    def confirm():
        with requests.Session() as client:
            client.trust_env = False
            client.cookies.update(session.cookies)
            return post("confirm", {"confirmation":nonce}, client)["state"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _:confirm(), range(2)))
    assert sorted(outcomes) == ["BLOQUEADO","CONCLUIDO"], outcomes
    result = post("ask", {"capability":"department.list"})
    assert sum(row["department"] == name for row in result["evidence"]) == 1
    assert all(row["department"] != "Adam outra entidade" for row in result["evidence"])
    assert post("ask", {"capability":"department.create","params":{"name":name}})["state"] == "SEM_ALTERACAO"
    plan = post("ask", {"capability":"department.update_description","params":{"department":name,"description":"Verificação local"}})
    assert post("confirm", {"confirmation":plan["confirmation"]})["state"] == "CONCLUIDO"
    plan = post("ask", {"capability":"department.create","params":{"name":name+" Cancelado"}})
    assert post("confirm", {"confirmation":plan["confirmation"],"cancel":True})["state"] == "CANCELADO"

    menu = post("ask", {"capability":"menu.check_visibility","params":{"menu":"sessoes"}})
    assert menu["state"] == "VALIDADO", menu
    profile_name = name + " Consulta"
    profile_menu = name + " Menu"
    new_menu = post("ask", {"capability":"menu.create","params":{"name":profile_menu}})
    assert new_menu["state"] == "AGUARDANDO_CONFIRMACAO", new_menu
    assert post("confirm", {"confirmation":new_menu["confirmation"]})["state"] == "CONCLUIDO"
    plan = post("ask", {"capability":"profile.create","params":{"name":profile_name,
                "menu":profile_menu,"tab":"Todos os cabeçalhos"}})
    assert plan["state"] == "AGUARDANDO_CONFIRMACAO", plan
    response = post("confirm", {"confirmation":plan["confirmation"]})
    assert response["state"] == "CONCLUIDO", response
    plan = post("ask", {"capability":"function.create","params":{"name":name+" Função","profile":profile_name}})
    assert plan["state"] == "AGUARDANDO_CONFIRMACAO", plan
    response = post("confirm", {"confirmation":plan["confirmation"]})
    assert response["state"] == "CONCLUIDO", response
    assert post("ask", {"capability":"function.list"})["state"] == "VALIDADO"
    assert post("preventive", {})["state"] in {"VALIDADO","INCONCLUSIVO","SEM_ALTERACAO"}
    assert post("preventive", {})["state"] == "SEM_ALTERACAO"

def test_authenticated_local_pending_user(live_session):
    url, session = live_session
    token = uuid4().hex[:8]
    params = {"name":"Pessoa Adam "+token, "email":f"adam-{token}@example.invalid", "phone":"910000001"}
    headers = {"Origin":url}
    status = session.get(url+"/api/adam/status", timeout=90).json()
    assert status["available"]
    response = session.post(url+"/api/adam/ask", headers=headers,
                            json={"capability":"user.create","params":params}, timeout=90)
    assert response.status_code == 200 and response.json()["state"] == "AGUARDANDO_CONFIRMACAO", response.text[:300]
    response = session.post(url+"/api/adam/confirm", headers=headers,
                            json={"confirmation":response.json()["confirmation"]}, timeout=90)
    assert response.status_code == 200 and response.json()["state"] == "CONCLUIDO", response.text[:300]
    assert response.json()["evidence"][0]["status"] == "pending"
    response = session.post(url+"/api/adam/ask", headers=headers,
                            json={"capability":"user.create","params":params}, timeout=90)
    assert response.json()["state"] == "SEM_ALTERACAO"
    response = session.post(url+"/api/adam/ask", headers=headers,
                            json={"capability":"user.diagnose","params":{"user":params["email"]}}, timeout=90)
    assert response.json()["state"] == "CONFIGURACAO_INCOMPLETA", response.text[:300]


@pytest.mark.parametrize("size", [(1360,900),(390,844)])
def test_authenticated_widget_in_real_panel(live_session, size):
    from pathlib import Path
    from selenium import webdriver
    from selenium.webdriver.chrome.service import Service
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
    binary, driver_binary = os.getenv("ADAM_BROWSER_BIN"), os.getenv("ADAM_DRIVER_BIN")
    if not binary or not driver_binary:
        pytest.skip("Indicar Chromium e ChromeDriver locais.")
    url, session = live_session
    options = webdriver.ChromeOptions()
    options.binary_location = binary
    options.add_argument("--headless=new")
    options.add_argument("--disable-gpu")
    options.add_argument("--disable-background-networking")
    if size[0] < 500:
        options.add_experimental_option("mobileEmulation", {"deviceMetrics":{"width":size[0],"height":size[1],"pixelRatio":1}})
    driver = webdriver.Chrome(service=Service(driver_binary), options=options)
    try:
        driver.set_window_size(*size)
        driver.get(url+"/login")
        for cookie in session.cookies:
            driver.add_cookie({"name":cookie.name,"value":cookie.value,"path":cookie.path or "/"})
        driver.get(url+"/users/new?menu=sessoes")
        wait = WebDriverWait(driver, 90)
        wait.until(lambda d:d.find_element(By.CSS_SELECTOR, ".adam-toggle").is_displayed())
        driver.find_element(By.CSS_SELECTOR, ".adam-toggle").click()
        wait.until(lambda d:d.find_element(By.CSS_SELECTOR, ".adam-panel").is_displayed())
        driver.find_element(By.CSS_SELECTOR, ".adam-picker summary").click()
        try:
            button = wait.until(lambda d: next((b for b in d.find_elements(By.CSS_SELECTOR, ".adam-capabilities button")
                                                if b.text == "Listar departamentos" and b.is_displayed()), False))
        except Exception:
            state = driver.execute_async_script("const done=arguments[0];fetch('/api/adam/status').then(r=>r.json()).then(r=>done({available:r.available,can_administer:r.can_administer,capabilities:(r.capabilities||[]).map(c=>c.key)})).catch(e=>done({error:String(e)}))")
            print("Widget state:", state)
            print("Widget buttons:", [b.text for b in driver.find_elements(By.CSS_SELECTOR, ".adam-capabilities button")])
            print("Widget available label:", driver.find_element(By.CSS_SELECTOR, ".adam-status").text)
            raise
        button.click()
        wait.until(lambda d:"departamentos encontrados" in d.find_element(By.CSS_SELECTOR, ".adam-log").text)
        driver.find_element(By.CSS_SELECTOR, ".adam-log summary").click()
        if size[0] < 500:
            assert driver.execute_script("const r=document.querySelector('.adam-panel').getBoundingClientRect();return r.left >= 0 && r.right <= innerWidth")
        target = os.getenv("ADAM_SCREENSHOT_DIR")
        if target:
            driver.save_screenshot(str(Path(target)/f"adam-live-{size[0]}.png"))
        driver.find_element(By.CSS_SELECTOR, ".adam-close").click()
        assert not driver.find_element(By.CSS_SELECTOR, ".adam-panel").is_displayed()
    finally:
        driver.quit()

def test_authenticated_final_confirmation(live_session):
    url, session = live_session
    headers = {"Origin":url}
    name = "Adam Concorrência " + uuid4().hex[:8]
    plan = session.post(url+"/api/adam/ask", headers=headers, json={"capability":"department.create","params":{"name":name}}, timeout=90).json()
    assert plan["state"] == "AGUARDANDO_CONFIRMACAO", plan
    def confirm():
        with requests.Session() as client:
            client.trust_env=False
            client.cookies.update(session.cookies)
            data=client.post(url+"/api/adam/confirm", headers=headers,
                             json={"confirmation":plan["confirmation"]},timeout=90).json()
            return data["state"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes=list(pool.map(lambda _:confirm(),range(2)))
    assert sorted(outcomes)==["BLOQUEADO","CONCLUIDO"], outcomes

def test_local_transport_and_owner_configuration(live_session):
    url, session = live_session
    headers = {"Origin":url}
    def post(path, data):
        response = session.post(url+"/api/adam/"+path, json=data, headers=headers, timeout=90)
        assert response.status_code == 200, (path, response.status_code, response.text[:250])
        return response.json()
    def ask(capability, **params):
        return post("ask", {"capability":capability,"params":params})
    def change(capability, **params):
        planned = ask(capability, **params)
        assert planned["state"] == "AGUARDANDO_CONFIRMACAO", (capability, planned)
        saved = post("confirm", {"confirmation":planned["confirmation"]})
        assert saved["state"] == "CONCLUIDO", (capability, saved)
        return saved
    status = session.get(url+"/api/adam/status", timeout=90).json()
    if "transport.create" not in {cap["key"] for cap in status["capabilities"]}:
        pytest.skip("Este teste requer o ambiente staging simulado localmente.")
    previous = next((row["request"] for row in ask("transport.list")["evidence"] if row["current"]), None)
    token = uuid4().hex[:8]
    first = change("transport.create", description="Adam local "+token)["evidence"][0]["request"]
    second = change("transport.create", description="Adam local alternativa "+token)["evidence"][0]["request"]
    assert first != second
    change("transport.select", request=first)
    assert next(row for row in ask("transport.list")["evidence"] if row["request"] == first)["current"]
    name = "Adam local menu "+token
    change("menu.create", name=name)
    change("list.create_manual", menu=name, name="Turnos", value="Manha")
    change("list.add_option", menu=name, list="Turnos", value="Tarde")
    change("field.create_text", menu=name, name="Estado")
    change("field.create_text", menu=name, name="Observacao")
    change("condition.create_readonly", menu=name, trigger="Estado", field="Observacao", value="Fechado")
    department = "Adam local dept "+token
    plan = ask("department.create", name=department)
    assert plan["state"] == "AGUARDANDO_CONFIRMACAO", plan
    saved = post("confirm", {"confirmation":plan["confirmation"]})
    if saved["state"] == "BLOQUEADO":
        # Requests anteriores podem manter o objeto coletivo de departamentos bloqueado.
        assert previous and "outra request" in saved["message"], saved
        assert all(row["department"] != department for row in ask("department.list")["evidence"])
    else:
        assert saved["state"] == "CONCLUIDO", saved
    assert ask("process.diagnose",menu=name)["state"] == "VALIDADO"
    assert ask("list.add_option",menu=name,list="Turnos",value="Tarde")["state"] == "SEM_ALTERACAO"
    if previous:
        change("transport.select", request=previous)

def test_local_effective_authorizations_and_memberships(live_session):
    """Fixtures adicionais apenas no PostgreSQL descartável Adam."""
    if os.getenv("ADAM_LIVE_DOCKER_FIXTURES") != "1":
        pytest.skip("Requer autorização de fixtures no Docker local descartável.")
    import json
    import subprocess
    url, session = live_session
    headers = {"Origin":url}
    def post(path, payload):
        response = session.post(url+"/api/adam/"+path, json=payload, headers=headers, timeout=90)
        assert response.status_code == 200, (path, response.status_code, response.text[:250])
        return response.json()
    def ask(capability, **params):
        return post("ask", {"capability":capability,"params":params})
    def change(capability, **params):
        plan = ask(capability, **params)
        assert plan["state"] == "AGUARDANDO_CONFIRMACAO", (capability, plan)
        saved = post("confirm", {"confirmation":plan["confirmation"]})
        assert saved["state"] == "CONCLUIDO", (capability, saved)
        return saved
    token = uuid4().hex[:8]
    label = "Pessoa Teste "+token
    emails = ["adam-"+token+suffix+"@example.invalid" for suffix in ("a","b")]
    for index,email in enumerate(emails):
        change("user.create", name=label, email=email, phone="91000000"+str(index+2))
    seed = """
import os, json
from urllib.parse import urlsplit
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from appgenesis.models import Entity, EntityUser, User, MemberEntity, SidebarMenuSetting
from appgenesis.services.contactos_view import CONTACTOS_VIEW_MENU_KEY
u=urlsplit(os.environ["DATABASE_URL"].replace("postgresql+psycopg","postgresql"))
assert u.hostname=="adam-validation-db" and u.path=="/adam_validation"
with Session(create_engine(os.environ["DATABASE_URL"])) as db:
    entity=db.scalar(select(Entity).where(Entity.entity_number==1000,Entity.profile_scope=="owner"))
    assert entity is not None
    emails=json.loads(os.environ["ADAM_TEST_EMAILS"])
    assert all(email.startswith("adam-") and email.endswith("@example.invalid") for email in emails)
    for email in emails:
        user=db.scalar(select(User).where(User.login_email==email))
        scoped=db.scalar(select(EntityUser).where(EntityUser.login_email==email, EntityUser.entity_id==entity.id))
        link=db.scalar(select(MemberEntity).where(MemberEntity.member_id==user.member_id,MemberEntity.entity_id==entity.id))
        assert user.account_status==scoped.account_status=="pending"
        user.account_status=scoped.account_status="active"
        scoped.is_active=True
        link.status="active"
    config={"visibility_scopes":["owner"],"requires_admin":True, "process_visible_fields_configured":True,
            "additional_fields":[{"key":"custom_department","label":"Department","field_type":"text"},
                                 {"key":"custom_role","label":"Role","field_type":"list","list_source_type":"manual",
                                  "manual_list_key":"list_roles", "manual_list_items":["Lider Adam"]}],
            "process_visible_fields":["custom_department","custom_role"],
            "visible_fields":["custom_department","custom_role"],
            "process_visible_field_rows":[{"field_key":"custom_department","header_key":""},
                                          {"field_key":"custom_role","header_key":""}],
            "process_quantity_fields":[{"key":"departamento_cargo","mode":"multiply","max_items":5,
                                         "repeated_field_keys":["custom_department","custom_role"]}]}
    row=db.scalar(select(SidebarMenuSetting).where(SidebarMenuSetting.entity_id==entity.id,
                                                   SidebarMenuSetting.menu_key==CONTACTOS_VIEW_MENU_KEY))
    if row is None:
        row=SidebarMenuSetting(entity_id=entity.id,menu_key=CONTACTOS_VIEW_MENU_KEY,menu_label="Contactos")
        db.add(row)
    row.menu_config=json.dumps(config)
    row.is_active=True
    row.is_deleted=False
    db.commit()
"""
    subprocess.run(["docker","exec","-i","-e","ADAM_TEST_EMAILS="+json.dumps(emails),
                    "adam-validation-web","python","-"],input=seed,text=True,check=True,capture_output=True,timeout=90)
    assert ask("user.diagnose", user=label)["state"] == "INCONCLUSIVO"
    no_membership=ask("user.diagnose", user=emails[0])
    assert no_membership["state"] == "INCONCLUSIVO" and no_membership["evidence"][1]["memberships"] == []
    department = "Departamento "+token
    change("department.create", name=department)
    menu = "Reporte "+token
    change("menu.create", name=menu)
    profile = "Perfil "+token
    function = "Funcao "+token
    change("profile.create", name=profile, menu=menu, tab="Todos os cabeçalhos")
    change("function.create", name=function, profile=profile)
    change("function.bind_department_role", function=function, department=department, role="Lider Adam")
    absent=ask("authorization.diagnose",user=emails[0],menu=menu)
    assert absent["state"] == "SEM_PERMISSAO", absent
    change("user.assign_department", user=emails[0], department=department, role="Lider Adam")
    assert ask("user.diagnose", user=emails[0])["state"] == "VALIDADO"
    assert ask("authorization.diagnose", user=emails[0],menu=menu)["state"] == "VALIDADO"
    change("function.assign_user",user=emails[0],function=function)
    change("user.remove_department",user=emails[0],department=department,role="Lider Adam")
    assert ask("authorization.diagnose",user=emails[0],menu=menu)["state"] == "VALIDADO"
    change("function.remove_user", user=emails[0],function=function)
    assert ask("authorization.diagnose",user=emails[0],menu=menu)["state"] == "SEM_PERMISSAO"
    change("department.set_status",department=department,status="inativo")
    assert ask("department.diagnose",department=department)["state"] == "CONFIGURACAO_INCOMPLETA"

def test_local_manual_configuration_and_unknown_requests(live_session):
    url, session = live_session
    headers = {"Origin":url}
    def post(path, payload):
        response = session.post(url+"/api/adam/"+path, json=payload, headers=headers,timeout=90)
        assert response.status_code == 200, (path, response.status_code, response.text[:250])
        return response.json()
    unknown=post("ask", {"message":"Desenvolver uma integração lunar inexistente", "params":{}})
    assert unknown["state"] == "INCONCLUSIVO" and unknown["capabilities"]
    prohibited=session.post(url+"/api/adam/ask",headers=headers,
                            json={"capability":"sql.execute","params":{}},timeout=90)
    assert prohibited.status_code==403
    with requests.Session() as anonymous:
        anonymous.trust_env=False
        denied=anonymous.post(url+"/api/adam/ask",headers=headers,
                              json={"capability":"department.create","params":{"name":"Nao autorizado"}},timeout=90)
    assert denied.status_code in {401,403}
    name="Adam manual "+uuid4().hex[:8]
    plan=post("ask", {"capability":"department.create","params":{"name":name}})
    assert plan["state"]=="AGUARDANDO_CONFIRMACAO",plan
    manual=session.post(url+"/users/departments/save",headers=headers,
                        data={"departments_mode":"create","departments_label":name,
                              "departments_status":"ativo","departments_description":"Fixture manual"},
                        timeout=90,allow_redirects=False)
    assert manual.status_code in {302,303} and "/users/new" in manual.headers["location"], manual.headers.get("location")
    blocked=post("confirm", {"confirmation":plan["confirmation"]})
    assert blocked["state"]=="BLOQUEADO",blocked
    result=post("ask", {"capability":"department.list"})
    assert sum(row["department"]==name for row in result["evidence"])==1

def test_local_preventive_reports_inconsistent_configuration(live_session):
    if os.getenv("ADAM_LIVE_DOCKER_FIXTURES") != "1":
        pytest.skip("Requer fixtures no Docker local descartável.")
    import subprocess
    url, session = live_session
    token=uuid4().hex[:8]
    label="Fixture inconsistente "+token
    seed = """
import os
from urllib.parse import urlsplit
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from appgenesis.models import Entity, User
from appgenesis.services.entity_menu_data import get_entity_menu_data, set_entity_menu_data
from appgenesis.admin_subprocesses.repositories.functions_repository import FUNCTIONS_MENU_KEY, FUNCTIONS_MENU_CONFIG_KEY
url=urlsplit(os.environ["DATABASE_URL"].replace("postgresql+psycopg","postgresql"))
assert url.hostname=="adam-validation-db" and url.path=="/adam_validation"
with Session(create_engine(os.environ["DATABASE_URL"])) as db:
    entity=db.scalar(select(Entity).where(Entity.entity_number==1000,Entity.profile_scope=="owner"))
    actor=db.scalar(select(User).where(User.login_email=="adam-ci@example.invalid"))
    tag=os.environ["ADAM_TEST_TAG"]
    functions=get_entity_menu_data(db,entity.id,FUNCTIONS_MENU_KEY,FUNCTIONS_MENU_CONFIG_KEY,[])
    functions.append({"key":"adam_fixture_"+tag,"label":"Fixture inconsistente "+tag,"status":"ativo",
                      "system_profile":"default","entity_number":"1000","visibility_scope_mode":"owner",
                      "authorization_profiles":["perfil_inexistente_"+tag]})
    set_entity_menu_data(db,entity.id,FUNCTIONS_MENU_KEY,FUNCTIONS_MENU_CONFIG_KEY,functions)
    data=get_entity_menu_data(db,entity.id,"adam",f"actor_{actor.id}",{})
    data.pop("preventive",None)
    set_entity_menu_data(db,entity.id,"adam",f"actor_{actor.id}",data)
    db.commit()
"""
    subprocess.run(["docker","exec","-i","-e","ADAM_TEST_TAG="+token,"adam-validation-web","python","-"],
                   input=seed,text=True,check=True,capture_output=True,timeout=90)
    headers={"Origin":url}
    def post(path,payload):
        response=session.post(url+"/api/adam/"+path,json=payload,headers=headers,timeout=90)
        assert response.status_code==200
        return response.json()
    assert post("settings",{"enabled":True,"execution":True,"preventive":True})["state"]=="VALIDADO"
    first=post("preventive",{})
    assert first["state"]=="INCONCLUSIVO",first
    expected={"function":label,"missing_profiles":1}
    assert expected in first["evidence"]
    assert post("preventive",{})["state"]=="SEM_ALTERACAO"
    assert expected in post("ask",{"capability":"configuration.check","params":{}})["evidence"]

def test_local_multi_entity_session_isolation(live_session):
    if os.getenv("ADAM_LIVE_DOCKER_FIXTURES") != "1":
        pytest.skip("Requer fixtures no Docker local descartável.")
    import json
    import subprocess
    url, session=live_session
    headers={"Origin":url}
    token=uuid4().hex[:8]
    email="adam-multi-"+token+"@example.invalid"
    password="Local-Adam-"+uuid4().hex
    plan=session.post(url+"/api/adam/ask",headers=headers,timeout=90,
                      json={"capability":"user.create","params":{"name":"Adam Multi "+token,
                                                                  "email":email,"phone":"910000003"}}).json()
    assert plan["state"]=="AGUARDANDO_CONFIRMACAO",plan
    assert session.post(url+"/api/adam/confirm",headers=headers,timeout=90,
                        json={"confirmation":plan["confirmation"]}).json()["state"]=="CONCLUIDO"
    seed="""
import os,json
from urllib.parse import urlsplit
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from appgenesis.models import Entity, User, Member, MemberEntity
from appgenesis.models.department import Department
from appgenesis.services.passwords import hash_password
from appgenesis.services.entity_scoped_sync import sync_entity_scoped_account
from appgenesis.services.owner_admin_function import ensure_owner_admin_function_v1
from appgenesis.services.entity_menu_data import set_entity_menu_data
url=urlsplit(os.environ["DATABASE_URL"].replace("postgresql+psycopg","postgresql"))
assert url.hostname=="adam-validation-db" and url.path=="/adam_validation"
with Session(create_engine(os.environ["DATABASE_URL"])) as db:
    owner=db.scalar(select(Entity).where(Entity.entity_number==1000))
    other=db.scalar(select(Entity).where(Entity.entity_number==1002))
    assert owner and other and owner.id!=other.id
    email=os.environ["ADAM_TEST_EMAIL"]
    assert email.startswith("adam-multi-") and email.endswith("@example.invalid")
    user=db.scalar(select(User).where(User.login_email==email))
    assert user.account_status=="pending"
    user.account_status="active"
    user.system_type="owner"
    user.password_hash=hash_password(os.environ["ADAM_TEST_PASSWORD"])
    member=db.get(Member,user.member_id)
    link=db.scalar(select(MemberEntity).where(MemberEntity.member_id==member.id,MemberEntity.entity_id==owner.id))
    link.status="active"
    db.add(MemberEntity(member_id=member.id,entity_id=other.id,status="active"))
    db.flush()
    sync_entity_scoped_account(db,member,user,password_hash=user.password_hash)
    db.flush()
    ensure_owner_admin_function_v1(db.connection())
    for entity,label in ((owner,"A"),(other,"B")):
        db.add(Department(entity_id=entity.id,name="Adam Escopo "+label+" "+os.environ["ADAM_TEST_TAG"],is_active=True))
        if entity.id==other.id:
            set_entity_menu_data(db,entity.id,"adam","settings",{"enabled":True,"execution":False,"preventive":False})
    db.commit()
    print(json.dumps([owner.id,other.id]))
"""
    seed_result=subprocess.run(["docker","exec","-i","-e","ADAM_TEST_EMAIL="+email,
                                "-e","ADAM_TEST_PASSWORD="+password,"-e","ADAM_TEST_TAG="+token,
                                "adam-validation-web","python","-"],input=seed,text=True,check=True,
                               capture_output=True,timeout=90)
    owner_id, other_id=json.loads(seed_result.stdout.strip())
    for entity_id,expected,excluded in [(owner_id,"A","B"),(other_id,"B","A")]:
        with requests.Session() as client:
            client.trust_env=False
            response=client.post(url+"/login",headers=headers,timeout=90,allow_redirects=False,
                                 data={"email":email,"password":password,"login_mode":"admin","entity_id":entity_id})
            assert response.status_code in {302,303},response.status_code
            status=client.get(url+"/api/adam/status",timeout=90).json()
            assert status["available"],status
            result=client.post(url+"/api/adam/ask",headers=headers,timeout=90,
                               json={"capability":"department.list","params":{}})
            assert result.status_code==200
            names={row["department"] for row in result.json()["evidence"]}
            assert "Adam Escopo "+expected+" "+token in names
            assert "Adam Escopo "+excluded+" "+token not in names
            if entity_id==other_id:
                denied=client.post(url+"/api/adam/ask",headers=headers,timeout=90,
                                   json={"capability":"department.create","params":{"name":"Nao autorizado"}})
                assert denied.status_code==403

def test_authenticated_adam_settings_tab(live_session):
    from selenium import webdriver
    from selenium.webdriver.chrome.service import Service
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait

    binary, driver_binary = os.getenv("ADAM_BROWSER_BIN"), os.getenv("ADAM_DRIVER_BIN")
    if not binary or not driver_binary:
        pytest.skip("Indicar Chromium e ChromeDriver locais.")
    url, session = live_session
    headers = {"Origin":url}
    original = session.get(url+"/api/adam/status", timeout=90).json()["settings"]
    disabled = {"enabled":False, "execution":False, "preventive":False}
    assert session.post(url+"/api/adam/settings", json=disabled, headers=headers,
                        timeout=90).json()["state"] == "VALIDADO"
    options = webdriver.ChromeOptions()
    options.binary_location = binary
    options.add_argument("--headless=new")
    options.add_argument("--disable-gpu")
    options.add_argument("--disable-background-networking")
    driver = webdriver.Chrome(service=Service(driver_binary), options=options)
    try:
        driver.set_window_size(1360, 900)
        driver.get(url+"/login")
        for cookie in session.cookies:
            driver.add_cookie({"name":cookie.name,"value":cookie.value,"path":cookie.path or "/"})
        driver.get(url+"/users/new?menu=home")
        wait = WebDriverWait(driver, 90)
        admin = wait.until(lambda d: next((b for b in d.find_elements(By.CSS_SELECTOR, "#app-sidebar button")
                                           if b.text.strip()=="Administrativo" and b.is_displayed()), False))
        admin.click()
        tab = wait.until(lambda d: next(iter(d.find_elements(
            By.CSS_SELECTOR, "#submenu-items a[href$='#adam-settings-card']")), False))
        if not tab.is_displayed():
            wait.until(lambda d: d.find_element(By.CSS_SELECTOR, "#submenu-items .appgenesis-tabs-more-btn-v1").is_displayed())
            driver.find_element(By.CSS_SELECTOR, "#submenu-items .appgenesis-tabs-more-btn-v1").click()
            tab = wait.until(lambda d: next((b for b in d.find_elements(By.CSS_SELECTOR, ".appgenesis-tabs-more-item-v1")
                                             if b.text.strip()=="Adam" and b.is_displayed()), False))
        tab.click()
        card = wait.until(lambda d: d.find_element(By.ID, "adam-settings-card")
                          if d.find_element(By.ID, "adam-settings-card").is_displayed() else False)
        wait.until(lambda d: card.find_element(By.NAME,"enabled").is_enabled())
        assert not driver.find_element(By.CSS_SELECTOR, ".adam-toggle").is_displayed()
        for key in ("enabled","execution","preventive"):
            field = card.find_element(By.NAME,key)
            assert not field.is_selected()
            field.click()
        card.find_element(By.CSS_SELECTOR, "button[type=submit]").click()
        wait.until(lambda d: "Configuração do Adam atualizada." in card.find_element(By.CSS_SELECTOR, ".adam-settings-status").text)
        assert session.get(url+"/api/adam/status",timeout=90).json()["settings"] == {
            "enabled":True,"execution":True,"preventive":True}
        driver.get(url+"/users/new?menu=administrativo&admin_tab=adam#adam-settings-card")
        card = wait.until(lambda d: d.find_element(By.ID,"adam-settings-card")
                          if d.find_element(By.ID,"adam-settings-card").is_displayed() else False)
        wait.until(lambda d: card.find_element(By.NAME,"enabled").is_enabled())
        assert all(card.find_element(By.NAME,key).is_selected() for key in ("enabled","execution","preventive"))
        target = os.getenv("ADAM_SCREENSHOT_DIR")
        if target:
            from pathlib import Path
            driver.save_screenshot(str(Path(target)/"adam-admin-tab.png"))
        driver.get(url+"/users/new?menu=home")
        wait.until(lambda d: d.find_element(By.CSS_SELECTOR,".adam-toggle").is_displayed())
        driver.find_element(By.CSS_SELECTOR,".adam-toggle").click()
        assert not driver.find_elements(By.CSS_SELECTOR,"#adam-widget .adam-settings")
        assert driver.find_element(By.CSS_SELECTOR,".adam-message").is_displayed()
        if target:
            driver.save_screenshot(str(Path(target)/"adam-chat-clean.png"))
    finally:
        driver.quit()
        restored = {key:bool(original.get(key)) for key in disabled}
        assert session.post(url+"/api/adam/settings",json=restored,headers=headers,
                            timeout=90).json()["state"] == "VALIDADO"
