"""Turn a text into the words and word pairs we count. Tuned for English and German."""
import re

NOISE = re.compile(r"https?://\S+|www\.\S+|\S+\.(?:com|de|org|net)\S*|@[\w.\-]+")
WORD = re.compile(r"[^\W\d_](?:[\w'’\-]*\w)?")

STOP = set("""
a about after again all also always am an and any are as at back be because been before being best but by can
can't come could day did didn't do does doesn't doing don't down even every first for from get getting go going
good got great had has have having he her here him his how i i'm i've if in into is isn't it it's its just know
last let like literally look looking lot love made make man many may maybe me mean more most much must my need
never new no not nothing now of off oh ok on one only or other our out over own people please really right said
same say see she should so some someone something still such sure take than thank thanks that that's the their
them then there these they they're thing things think this those though three time to today tomorrow too two
under until up us use used very want was way we well were what when where which while who why will with won't
work world would yeah year years yes yesterday yet you you're your
aber alle allem allen aller alles als also am an andere anderen auch auf aus bei beim bin bis bist bitte da
dabei dafür damit dann danke daran darauf das dass davon dazu dein deine dem den denn der des deshalb dich die
dies diese diesem diesen dieser dieses dir doch dort du durch eben ein eine einem einen einer eines einfach
einmal er erst es etwas euch euer für ganz gar gegen gehen geht gerade gern gibt gut gute guten hab habe haben
halt hat hatte hatten hier hin hinter ich ihm ihn ihnen ihr ihre ihrem ihren ihrer im immer in ins irgendwie ist
ja jahr jahre jede jeder jetzt kann kannst kein keine keinen klar können könnte leider macht machen mal man mehr
mein meine meinem meinen meiner menschen mich mir mit morgen morgens muss müssen nach nein nicht nichts nie noch
nun nur ob oder ohne schon schön sehr sein seine seinem seinen seiner seit selbst sich sie sind so sogar soll
sollte sondern sonst tag über um und uns unser unsere unter viel viele vielleicht vom von vor wann war waren
warum was weg weil weiter welche wenn wer werden wie wieder will wir wird wirklich wo wurde wurden zu zum zur
zwei zwischen heute gestern
""".split())


def terms(text: str, limit: int = 60) -> set[str]:
    words = [w.replace("’", "'") for w in WORD.findall(NOISE.sub(" . ", text).lower())]
    out, previous = set(), None
    for w in words:
        if len(w) < 3 or w in STOP:
            previous = None
            continue
        out.add(w)
        if previous:
            out.add(f"{previous} {w}")
        previous = w
        if len(out) >= limit:
            break
    return out
