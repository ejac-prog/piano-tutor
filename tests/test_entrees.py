"""Après npm run build, exécuter python3 tests/test_entrees.py avec Playwright et Chromium."""
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


DIST = Path(__file__).resolve().parents[1] / "dist"
PORTRAIT = {"width": 410, "height": 800}
PAYSAGE = {"width": 1024, "height": 800}
SIMULATION = """
window.commits=0;
window.__REACT_DEVTOOLS_GLOBAL_HOOK__={
  supportsFiber:true, inject:()=>1, onCommitFiberRoot:()=>commits++, onCommitFiberUnmount:()=>{}
};
window.minuteries=new Set();
const installer=window.setInterval.bind(window), retirer=window.clearInterval.bind(window);
window.setInterval=(fn,ms,...args)=>{
  const id=installer(fn,ms,...args);
  if(ms===40)minuteries.add(id);
  return id;
};
window.clearInterval=id=>{minuteries.delete(id); retirer(id)};
window.demandes=[]; window.pistes=[]; window.contextes=0; window.analyses=0;
Object.defineProperty(navigator,'mediaDevices',{value:{
  getUserMedia:()=>new Promise((resolve,reject)=>demandes.push({resolve,reject}))
}});
window.autoriser=i=>{
  const piste={active:true,stop(){this.active=false}};
  pistes.push(piste);
  demandes[i].resolve({getTracks:()=>[piste]});
};
window.AudioContext=class {
  constructor(){contextes++}
  createMediaStreamSource(){return {connect(){}}}
  createAnalyser(){
    if(window.panne)throw Error('Test');
    return {getFloatTimeDomainData(){analyses++}};
  }
  close(){contextes--;return Promise.resolve()}
};
window.piano={name:"Test"};
window.acces={inputs:new Map([["test",piano]])};
Object.defineProperty(navigator,"requestMIDIAccess",{value:()=>new Promise(resolve=>{
  window.brancher=()=>resolve(acces);
})});
"""


def local(route):
    url = urlsplit(route.request.url)
    fichier = (DIST / (url.path.lstrip("/") or "index.html")).resolve()
    if url.hostname == "piano.invalid" and DIST in fichier.parents and fichier.is_file():
        route.fulfill(path=fichier)
    else:
        route.abort()


def verifier_arret(page):
    avant = page.evaluate("analyses")
    page.wait_for_timeout(450)
    bilan = page.evaluate("[pistes.filter(p=>p.active).length, contextes, minuteries.size, analyses]")
    assert bilan == [0, 0, 0, avant], bilan


def verifier_entrees(page):
    micro = page.get_by_role("button", name="🎤 Micro")
    couper = page.get_by_role("button", name="Couper", exact=True)
    midi = page.get_by_role("button", name="→ MIDI")
    actif = page.get_by_text("Micro actif", exact=True)
    alerte = page.get_by_role("alert")

    micro.click()
    page.get_by_text("Micro en attente").wait_for()
    couper.click()
    page.evaluate("autoriser(0)")
    verifier_arret(page)
    assert page.evaluate("analyses") == 0

    micro.click()
    page.evaluate("window.panne=true; autoriser(1)")
    alerte.wait_for()
    assert alerte.count() == 1 and not actif.count()
    verifier_arret(page)
    page.evaluate("window.panne=false")
    micro.click()
    page.evaluate("demandes[2].reject(new DOMException('Test','NotAllowedError'))")
    page.get_by_text("Accès au micro refusé").wait_for()
    assert not couper.count()

    micro.click()
    page.evaluate("autoriser(3)")
    actif.wait_for()
    page.wait_for_function("analyses>0")
    page.set_viewport_size(PAYSAGE)
    page.get_by_title("Micro actif").wait_for()
    assert page.evaluate("minuteries.size") == 1
    couper.click()
    verifier_arret(page)
    page.set_viewport_size(PORTRAIT)
    micro.click()
    page.evaluate("autoriser(4)")
    actif.wait_for()
    midi.click()
    page.evaluate("brancher()")
    page.get_by_text("MIDI · Test").wait_for()
    assert page.evaluate("typeof piano.onmidimessage") == "function"
    verifier_arret(page)

    page.get_by_role("button", name="→ Micro").click()
    assert page.evaluate("!piano.onmidimessage && !acces.onstatechange")
    midi.click()
    page.evaluate("autoriser(5)")
    verifier_arret(page)
    # Le clavier arrive après la nouvelle demande de micro.
    page.get_by_role("button", name="→ Micro").click()
    page.evaluate("brancher(); autoriser(6)")
    actif.wait_for()
    assert page.evaluate("!piano.onmidimessage && !acces.onstatechange")
    page.evaluate("pistes.at(-1).onended()")
    verifier_arret(page)
    micro.click()
    page.evaluate("autoriser(7)")
    actif.wait_for()
    page.evaluate("window.dispatchEvent(new Event('pagehide'))")
    verifier_arret(page)
    print("Coupure, annulation, erreurs, rotation, clavier, déconnexion et fermeture vérifiées.")


def verifier_navigation(page):
    onglets = page.get_by_role("group", name="Leçons").get_by_role("button")
    for largeur, hauteur in [(320, 660), (390, 844), (844, 390), (768, 1024)]:
        page.set_viewport_size({"width": largeur, "height": hauteur})
        for morceau in ("A Thousand Years", "Zombie"):
            page.get_by_role("button", name=morceau).click()
            onglets.first.click()
            assert onglets.count() == 8
            assert onglets.first.get_attribute("aria-pressed") == "true"
            assert onglets.evaluate_all("""boutons => boutons.every(b => {
              const texte = b.lastElementChild, rect = b.getBoundingClientRect();
              return rect.left >= 0 && rect.right <= innerWidth &&
                texte.scrollWidth <= texte.clientWidth &&
                texte.scrollHeight <= texte.clientHeight &&
                parseFloat(getComputedStyle(texte).fontSize) >= 10;
            })"""), (largeur, morceau)
            # Le doigté de la main gauche reste visible entre les touches noires.
            repere = page.get_by_text("G1", exact=True).first
            repere.scroll_into_view_if_needed()
            assert repere.evaluate("""el => {
              const range = document.createRange();
              range.selectNodeContents(el);
              const r = range.getBoundingClientRect();
              return [r.left + 1, r.right - 1].every(x =>
                document.elementFromPoint(x, r.top + r.height / 2) === el);
            }"""), (largeur, morceau)
    page.set_viewport_size(PORTRAIT)
    print("Les huit intitulés et le doigté sont visibles pour les deux morceaux.")


def verifier_repos(page):
    page.wait_for_timeout(350)
    avant = page.evaluate("commits")
    page.wait_for_timeout(5000)
    delta = page.evaluate("commits") - avant
    assert avant > 0 and delta == 0, (avant, delta)
    print(page.viewport_size, "Aucun rendu supplémentaire pendant 5 secondes.")
    for lecon in ["Arpèges", "Riff d'intro", "La mélodie", "Les deux mains",
                  "Tempo réel", "Performance", "Solfège rythmé", "Les 4 accords"]:
        page.get_by_role("button", name=lecon).click()
        page.wait_for_timeout(180)
        avant = page.evaluate("commits")
        page.wait_for_timeout(160)
        assert page.evaluate("commits") == avant, lecon


if __name__ == "__main__":
    with sync_playwright() as pw:
        navigateur = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
        for taille in (PAYSAGE, PORTRAIT):
            page = navigateur.new_page(viewport=taille, service_workers="block")
            page.set_default_timeout(3500)
            erreurs = []
            page.on("pageerror", lambda e: erreurs.append(str(e)))
            page.route("**/*", local)
            page.add_init_script(SIMULATION)
            page.goto("https://piano.invalid/")
            verifier_repos(page)
            if taille == PORTRAIT:
                verifier_entrees(page)
                verifier_navigation(page)
            assert not erreurs, erreurs
            page.close()
        navigateur.close()
