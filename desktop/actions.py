"""Recognize offers in speech and negotiate a small set of native game actions."""

import re
from dataclasses import dataclass


SCHEMA = """
CREATE TABLE IF NOT EXISTS action_offers (
    campaign TEXT NOT NULL, npc TEXT NOT NULL, turn_id TEXT NOT NULL,
    kind TEXT NOT NULL, gold INTEGER NOT NULL CHECK(gold BETWEEN 0 AND 10000),
    target TEXT NOT NULL DEFAULT '',
    quantity INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL CHECK(status IN ('quoted','accepted','claimed')),
    PRIMARY KEY (campaign, turn_id)
);
CREATE INDEX IF NOT EXISTS actor_action_offers ON action_offers(campaign,npc);
"""

KINDS = ("hire", "dismiss", "dice", "undress", "change_clothes", "dispatch", "gather", "treat", "repair", "guard")
DIRECTIONS = ("north","northeast","east","southeast","south","southwest","west","northwest")
POST_NAME = re.compile(r"[a-z][a-z0-9 -]{0,23}")
ONE_GARMENT = r"(?:one|a|your|that|the) (?:outer garment|piece of outer (?:gear|clothing))"
PATTERNS = {
    "hire": r"\b(?:hire you|hir(?:e|ing) you as|(?:join|accompany|follow|guard|escort) me|"
            r"(?:be|act as) (?:my|our) (?:escort|guard|body ?guard|companion|mercenary)|come (?:along )?with me|work (?:for me|as my guard))\b",
    "treat": r"\b(?:patch me up|(?:treat|heal|tend to|bandage) my (?:wounds?|injur(?:y|ies))|(?:treat|heal) me)\b",
    "repair": r"\b(?:repair|mend|fix) (?:my (?:damaged |worn |equipped )?armou?r|the armou?r i(?:'m| am) wearing)\b",
    "dismiss": r"\b(?:dismiss you|stop following(?: me)?|you(?:'re| are) (?:dismissed|fired|free to go)|"
               r"your services are no longer (?:needed|required)|part ways|end (?:our|your) contract|leave my service)\b",
    "dice": r"\b(?:(?:play|roll|throw|toss)(?: (?:some|the|a|our|your|my|me at))? dice|"
            r"(?:game|round) of dice|(?:wager|bet) .{0,28}(?:on|at) dice)\b",
    "undress": r"\b(?:(?:take|taking|pull|slip) (?:all (?:of )?)?(?:your |that |the )?(?:ordinary |outer |top )?(?:clothes|clothing|shirt|robe|cloak|coat|jacket|tunic) off|"
               r"(?:remove|take off|shed) (?:all (?:of )?)?(?:your |that |the )?(?:ordinary |outer |top )?(?:clothes|clothing|shirt|robe|cloak|coat|jacket|tunic)|"
               rf"(?:remove|take off|shed) {ONE_GARMENT}|(?:take|pull|slip) {ONE_GARMENT} off|undress)\b",
    "dispatch": r"\b(?:scout (?:ahead|around|the area|the road|the route|for me|out|nearby|this area)|"
                r"go (?:on |out on )?(?:a |an )?(?:solo |scouting )(?:mission|job|patrol|trip)|"
                r"send you (?:on |out on )?(?:a |an )?(?:solo |scouting )(?:mission|job|patrol|trip)|"
                r"make (?:a |the )?(?:local |scouting )?patrol)\b",
}
PATTERNS = {kind: re.compile(pattern, re.I) for kind, pattern in PATTERNS.items()}
CONFIRM = re.compile(r"^(?:(?:yes|okay|ok|aye|sure)[, ]*)?(?:i accept(?: (?:your|the) (?:price|offer|terms))?|"
                     r"agreed|deal|you have a deal|let's do it|go ahead|that works|yes|okay|ok|aye|sure)$", re.I)
COUNTER = re.compile(r"^(?:what about|would you take|how about|i(?:'ll| will) (?:give|pay|offer)|"
                     r"my offer is|i (?:offer|can pay)|for)\b", re.I)
NEGATED = re.compile(r"\b(?:not|don't|never|won't|wouldn't|will not|shouldn't|should not|refuse to|"
                     r"not to|cannot|can't|no longer want to|not interested)\b", re.I)
INDIRECT = re.compile(r"\b(?:pretend|imagine|suppose|hypothetically|what if|if (?:i|we) were|"
                      r"what (?:does|did) .+ mean|what (?:are|is) (?:the|your) rules|"
                      r"(?:said|says|say|told|asked|asks|heard|wondered|wrote) .{0,100}|"
                      r"(?:he|she|they|someone|someone else|my friend) (?:will|could|wants? to|might)|"
                      r"how (?:do|does|did|can) (?:one|people|someone|you) |"
                      r"(?:last|next) (?:time|year|month)|yesterday|someday|tomorrow)\b", re.I)
DIRECT = re.compile(r"^(?:(?:please|hey|say|well|so|okay|alright)[, ]+)*(?:"
                    r"(?:can|could|may|shall|should|would|will) (?:i|we|you)\b|"
                    r"i(?: want| need| would| will| can| offer| propose| wish| dismiss| hire|'ll|'d|'m willing)\b|"
                    r"how (?:much|many|about)\b|do you (?:want|wish|care) to\b|what (?:would|do) you\b|let(?:'?s| us| me)\b|"
                    r"join|accompany|hire|escort|guard|follow|stop following|come with|be my|roll|play|throw|"
                    r"take|remove|shed|undress|scout|go|make a patrol|you(?:'re| are)|act as|"
                    r"collect|gather|fetch|find|bring|harvest|treat|heal|patch|tend|bandage|repair|mend|fix|"
                    r"part ways|end (?:our|your)|dismiss|leave my service|a (?:round|game) of dice|for \d|if i (?:pay|give|offer) you)")
PRICE_QUESTION = re.compile(r"\b(?:how much|how many|what (?:would|do) you (?:charge|take)|your (?:price|fee)|"
                            r"(?:would|will|could|can) \w+ gold be enough)\b", re.I)
SENSITIVE = re.compile(r"\b(?:underwear|naked|nude|underclothes|underpants|everything|"
                       r"kill|attack|rob|steal|assassinate)\b", re.I)
REMOTE = re.compile(r"\b(?:to|toward|towards|as far as|as far away as|in|near|outside)\s+"
                    r"(?!this (?:area|town)|the (?:area|vicinity|neighborhood|neighbourhood)|here\b)\w+", re.I)
NUMBERS = dict(zip("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(),range(20)))
NUMBERS.update(dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(),range(20,100,10))))
NUMBER = "(?:" + "|".join([*NUMBERS, "hundred", "thousand", "and", "a", "an"]) + ")"
AMOUNT = re.compile(r"(?<![\w.])([+-]?\d[\d,.]*|" + NUMBER + "(?:[ -]+" + NUMBER + r")*)\s+(?:gold(?: pieces?)?|coins?|septims?|drakes?)\b", re.I)
MISSION = re.compile(r"\b(?:scouting|gathering|collection|patrol|mission|expedition|scout's (?=report))\b")
REPORT_REQUEST = re.compile(
    r"^(?:(?:please|well|so|hey)[, ]+)*(?:(?:can|could|would) you )?(?:how(?:'s| is| was| did)|what(?:'s| is| was| did| happened| have)|"
    r"(?:give|show|read|tell|bring) (?:me|us)|any (?:news|word|update|report)|"
    r"(?:your |the |a )?(?:status|report|results?|update) (?:of|on|from)|did you (?:find|see|encounter|fight|return))\b"
    r"|^(?:your |the )?(?:scouting|gathering|collection|mission|patrol|expedition) (?:status|report|results?|update)(?: please)?$"
)
CONTEXTUAL_REPORT = re.compile(
    r"^(?:(?:well|so)[, ]+)?(?:how (?:did it go|is it going|did things go)|how's it going with (?:it|the job)|"
    r"how (?:was|is) the job|any (?:news|word|update) on (?:it|the job)|what did you find(?: out)?|"
    r"(?:give|show) me your report|your report|do you have a report)(?: for me)?$"
)


GATHER_VERB = re.compile(r"\b(?P<verb>collect|gather|harvest|fetch|bring|find)\s+(?:(?:me|us)\s+)?")
GATHER_LIST = re.compile(r"^(?:what|which) (?:local )?(?:(?:resources?|ingredients?|supplies) are available|"
                         r"(?:(?:resources?|ingredients?|supplies) )?can (?:you|we) (?:collect|gather|harvest|fetch|find|bring))"
                         r"(?: for me)?(?: here| nearby)?$", re.I)
QUANTITY = re.compile(r"^(?P<number>[+-]?\d+(?:[.,]\d+)?|zero|one|two|three|four|five|six|seven|eight|nine|ten|"
                      r"a few|a handful of|a|an|some|several|many)\s+(?:(?:pieces?|units?|portions?|samples?|"
                      r"bundles?|piles?|lots?)\s+of\s+)?", re.I)


@dataclass(frozen=True)
class Resource:
    id: str
    name: str
    quantity: int
    explicit_quantity: bool = True

    def terms(self):
        return f"{self.quantity} {'unit' if self.quantity == 1 else 'units'} of {self.name}"


@dataclass(frozen=True)
class Decision:
    spoken: str
    kind: str = ""
    gold: int = 0
    status: str = ""
    consider: bool = False
    usual_fee: int = 0
    resource: Resource | None = None
    repair_name: str = ""
    order: str = ""


def capabilities(value):
    if value is None:
        return None
    if not isinstance(value, dict) or not isinstance(value.get("available"), list):
        raise ValueError("Invalid action context.")
    available = value["available"]
    if len(available) > len(KINDS) or any(not isinstance(k, str) or k not in KINDS for k in available):
        raise ValueError("Invalid available action.")
    funds = {}
    for key in ("gold","npc_gold"):
        amount = value.get(key)
        if type(amount) is not int or not 0 <= amount <= 2147483647:
            raise ValueError("Game action context requires both gold balances.")
        funds[key] = amount
    status = value.get("mission_status","")
    if not isinstance(status, str) or len(status) > 480:
        raise ValueError("Invalid mission status.")
    target = value.get("outer_id") or value.get("outer_item") or ""
    if not isinstance(target,str) or len(target) > 256:
        raise ValueError("Invalid outer garment.")
    repair = value.get("repair_id","")
    repair_name = value.get("repair_name","")
    if not isinstance(repair,str) or len(repair) > 256 or not isinstance(repair_name,str) or len(repair_name)>160:
        raise ValueError("Invalid armor target.")
    listed = value.get("resources",[])
    if not isinstance(listed,list) or len(listed) > 8:
        raise ValueError("Invalid resource list.")
    resources = {}
    for row in listed:
        if not isinstance(row,dict):
            raise ValueError("Invalid resource.")
        rid,name,qty = (row.get(key) for key in ("id","name","quantity"))
        if (not isinstance(rid,str) or not rid.isprintable() or not 0 < len(rid.encode("utf-8")) <= 150 or not rid.strip()
                or rid != rid.strip() or rid in resources or not isinstance(name,str) or not name.isprintable()
                or not 0 < len(name.strip()) <= 100 or type(qty) is not int or not 1 <= qty <= 5):
            raise ValueError("Invalid resource identity or available quantity.")
        resources[rid] = Resource(rid,name.strip(),qty)
    # Optional extension outside 'available' so older companions can still chat.
    guard = value.get("bodyguard")
    posts = []
    duty = ""
    available = [k for k in available if k != "guard"]
    if guard is not None:
        if not isinstance(guard, dict) or not isinstance(guard.get("posts"), list):
            raise ValueError("Invalid bodyguard context.")
        posts = guard["posts"]
        if len(posts) > 8 or any(not isinstance(p,str) or not POST_NAME.fullmatch(p) for p in posts):
            raise ValueError("Invalid guard posts.")
        duty = guard.get("status","")
        if not isinstance(duty,str) or len(duty) > 180:
            raise ValueError("Invalid guard status.")
        available.append("guard")
    return {"available":frozenset(available), "posts":posts, "duty":duty, "mission_status":status.strip(), "target":target.strip().casefold(),
            "repair":repair.strip(),"repair_name":repair_name.strip(),"resources":resources, **funds}


def _resource_name(text):
    return "".join(c for c in text.casefold() if c.isalnum())


def _gather_request(words, context):
    """Extract a complete item phrase, leaving the separate gold offer intact."""
    match = GATHER_VERB.search(words)
    if not match:
        return None
    if re.search(r"\b(?:(?:can|should|where (?:can|do)) i |(?:i|we) (?:(?:can|will|usually|often|want to|am going to) )?|i'll )"
                 r"(?:go )?(?:collect|gather|harvest|fetch|find|bring)\b|\bpay me to (?:collect|gather|harvest|fetch|find|bring)\b",words):
        return None
    tail = words[match.end():]
    fee_at = re.search(r"\s+(?:for |in (?:exchange|return) for |and (?:i|we)(?:'ll| will| can) (?:pay|give|offer) )"
                       r"(?=.*\b(?:gold|coins?|septims?|drakes?|free)\b)",tail)
    if fee_at and re.search(r"\b(?:gold(?: pieces?)?|coins?|septims?|drakes?|free)\b[ ,]+(?:and|plus|or|except|unless|only|if)\b",tail[fee_at.start():]):
        return None, "", "Let's agree on one ingredient, quantity and fee at a time."
    end = match.end() + (fee_at.start() if fee_at else len(tail))
    phrase = re.sub(r"(?:,?\s+(?:for me|for us|nearby|here|please))+$","",words[match.end():end]).strip(" ,")
    count = QUANTITY.match(phrase)
    name = phrase[count.end():] if count else phrase
    token = _resource_name(name)
    stock = context["resources"] if context and "gather" in context["available"] else {}
    matches = []
    for entry in stock.values():
        base = _resource_name(entry.name)
        variants = {base,base+"s",base+"es",base[:-1]+"ies" if base.endswith("y") else base}
        if token in variants or name.casefold() == entry.id.casefold():
            matches.append(entry)
    # Everyday directions and requests for information are ordinary conversation.
    if match["verb"] in ("find","bring") and not matches and not count and not re.search(
            r"\b(?:me|us)\b", match[0]):
        return None
    if match["verb"] in ("find","bring") and re.match(r"(?:out\b|your\b|my\b|a (?:friend|person|healer|smith)\b)",phrase):
        return None
    currency = words[:match.end()] + " " + words[end:]
    if not matches:
        return None, currency, "I can't promise to collect that here. Which local ingredient did you have in mind?"
    if len(matches) != 1:
        return None, currency, "That name could mean more than one ingredient here. Which one do you mean?"
    entry = matches[0]
    raw = count["number"] if count else "one"
    if raw in ("some","several","many","a few","a handful of"):
        qty = 0
    elif raw in ("an","a"):
        qty = 1
    elif raw in NUMBERS:
        qty = NUMBERS[raw]
    else:
        qty = int(raw) if re.fullmatch(r"\d{1,4}",raw) else -1
    if not 1 <= qty <= entry.quantity:
        return None, currency, f"I can account for {entry.quantity} {'unit' if entry.quantity == 1 else 'units'} of {entry.name} here. Tell me the ingredient and how many to collect."
    return Resource(entry.id,entry.name,qty,count is not None),currency,""


def _price(text):
    amounts = AMOUNT.findall(text)
    if not amounts:
        if re.search(r"\b(?:no gold|for free|no stake|without (?:a wager|a stake|payment))\b",text):
            return 0
        # Never convert an unusual or malformed explicit stake into a free game.
        if re.search(r"\b(?:gold|coins?|septims?|drakes?)\b", text) and not PRICE_QUESTION.search(text):
            return -1
        return None
    if len(amounts) != 1:
        return -1
    remainder = AMOUNT.sub("",text)
    if re.search(r"\d|\b(?:or|instead of|except|per (?:day|week|hour)|each day)\b", remainder):
        return -1
    raw = amounts[0].casefold()
    if re.fullmatch(r"\d+|\d{1,3}(?:,\d{3})+",raw):
        value = int(raw.replace(",",""))
    elif re.fullmatch(r"[a-z -]+",raw):
        total = group = 0
        for word in re.split(r"[ -]+",raw):
            if word == "and":
                continue
            if word in ("a","an"):
                group += 1
            elif word == "hundred":
                group = (group or 1) * 100
            elif word == "thousand":
                total += (group or 1) * 1000
                group = 0
            else:
                group += NUMBERS[word]
        value = total + group
    else:
        return -1
    return value if value <= 10000 else -1


def _terms(kind, npc, disposition, rapport):
    occupation = str(npc.get("profession","")).casefold()
    background = str(npc.get("background","")).casefold()
    martial = any(w in occupation for w in ("warrior","guard","scout","mercenary","barbarian","knight","spellsword"))
    official = any(w in occupation for w in ("priest","ordinator","guard","noble","magistrate","monk"))
    outlaw = any(w in occupation for w in ("smuggler","thief","rogue","bandit","pirate"))
    clothing = kind in ("undress","change_clothes")
    if disposition < 22 or (disposition < 33 and clothing):
        return 0, "I'll make no bargain with you."
    if clothing and "vow of modesty" in background:
        return 0, "My dress is my own concern. Keep your gold."
    if kind in ("hire","dispatch","gather") and ("must stay" in background or "cannot leave" in background):
        return 0, "I have duties here. You'll need to ask someone else."
    if kind == "dice":
        return 0, ""
    if kind == "dispatch" and (martial or disposition >= 75):
        return 0, ""
    rate = {"hire":30 if martial or outlaw else 75, "undress":45 if outlaw else 85,
            "change_clothes":65 if outlaw else 95, "dispatch":30,"gather":20,"treat":15,"repair":20}[kind]
    return max(5, rate + (35 if official else 0) + (50 - disposition)//2 - rapport), ""


def _guard_request(words, context):
    if not context or "guard" not in context["available"]:
        return None
    words = re.sub(r"^(?:(?:please|(?:can|will|would|could) you)[, ]+)+", "", words)
    words = re.sub(r",? please$", "", words)
    if words in ("orders", "bodyguard orders", "what orders can i give you", "guard orders"):
        return Decision('Say "carry my items", "wait here", "follow me" or "go north". '
                        'For a room, say "mark this room as kitchen", then "go to the kitchen".')
    if words in ("list posts", "list rooms", "what rooms do you know"):
        return Decision(("My posts here are " + ", ".join(context["posts"]) + ".") if context["posts"]
                        else 'Stand at the post and say "mark this room as kitchen", or choose another name.')
    if words in ("guard status", "bodyguard status", "where are you going", "have you arrived"):
        return Decision(context["duty"] or "I'm following you.")
    def approve(order, reply):
        return Decision(reply, "guard", 0, "accepted", order=order)
    if words in ("wait", "wait here", "stay here", "hold position", "hold this position", "guard here", "guard this spot"):
        return approve("wait","I'll stand watch here.")
    if words in ("follow me", "guard me", "resume following", "come with me", "return to me", "come back"):
        return approve("follow","I'll come with you.")
    if (words in ("companion share", "share inventory", "show me your inventory", "open inventory",
                  "give my items back", "give me my items back", "carry items", "carry something for me",
                  "can i give you some items", "can i give you something to carry")
            or re.fullmatch(r"(?:carry|hold|give back|return) (?:this|these|some|my|the) "
                            r"[a-z0-9 '-]{1,65}(?: for me)?|(?:carry|hold) (?:this|these)(?: for me)?", words)):
        if not re.search(r"\b(?:or|and|then|if|unless)\b",words) and not NEGATED.search(words):
            return approve("share","Show me what to carry, or take back what you need.")
    if PATTERNS["dispatch"].search(words) or re.match(r"go (?:and )?(?:gather|collect|harvest|fetch)\b", words):
        return None  # keep the existing paid scouting/gathering negotiation
    mark = re.fullmatch(r"(?:mark|remember|name) (?:this (?:room|spot|post|place)|here) (?:as )?(?:the )?(.+)", words)
    forget = re.fullmatch(r"forget (?:the )?(?:room|post) (.+)", words)
    move = re.fullmatch(r"(?:go|walk|head|move|stand guard|wait|guard) (?:(?:to|towards?|in|at) )?(?:the )?(.+?)(?: and wait(?: there)?)?",words)
    if not (mark or forget or move):
        return None
    target = (mark or forget or move)[1].strip()
    if not POST_NAME.fullmatch(target) or re.search(r"\b(?:and|or|then|if|not|unless|maybe)\b",target):
        return Decision("Give me just one local direction or a short post name.")
    compass = re.sub(r"[- ]", "", target)
    if mark:
        if compass in DIRECTIONS or target in ("here", "there", "back"):
            return Decision("Choose another name for this spot.")
        return approve("mark:"+target, f"I'll mark your position as {target}.")
    if target in context["posts"]:
        return (approve("forget:"+target, f"I'll forget that post.") if forget
                else approve("post:"+target, f"I'll try to reach the {target} and wait there."))
    if move and compass in DIRECTIONS:
        return approve(compass, f"I'll look for a post to the {compass} and wait there.")
    return Decision('I need a marked spot in this area. Stand there and say "mark this room as kitchen", for instance.')


def negotiate(text, npc, context, relationship, prior):
    words = text.casefold().replace("’","'").strip(" \t\r\n.!?")
    guard = _guard_request(words, context)
    if guard:
        return guard
    status = context["mission_status"] if context else ""
    delivery = re.search(r"^(?:have|did) you (?:already )?(?:collect(?:ed)?|gather(?:ed)?|brought|bring|find|found)"
                         r"\s+(?:me |back )?(?:the |my |those |any )?(.+)$",words)
    if delivery:
        subject = _resource_name(delivery[1])
        known = context["resources"].values() if context else ()
        if (subject in {"ingredient","ingredients","resources","supplies","materials","whatirequested"}
                or any(_resource_name(item.name) == subject for item in known)
                or (status and (subject in _resource_name(status) or delivery[1] in ("it","them")))):
            return Decision(status or "I've no collection report to give you.")
    named_job = re.search(r"\b(?:your|the|that|this) (?:local )?(?:scouting|gathering|collection|mission|patrol|expedition)\b|"
                          r"\b(?:report|status|results?|update)\b",words)
    if (named_job and MISSION.search(words) and REPORT_REQUEST.search(words)) or (status and CONTEXTUAL_REPORT.fullmatch(words)):
        return Decision(status or "I've no scouting report to give you.")
    if GATHER_LIST.search(words):
        stock = context["resources"] if context and "gather" in context["available"] else {}
        options = ", ".join(entry.terms() for entry in stock.values())
        return Decision(f"Nearby I can gather {options}." if options else "I don't know of any ingredients I could collect here.")
    found = [kind for kind, pattern in PATTERNS.items() if pattern.search(words)]
    resource = None
    parsed = _gather_request(words,context)
    problem = ""
    currency = words
    if parsed:
        resource,currency,problem = parsed
        found.append("gather")
    amount = _price(currency)
    answering = False
    if not found and prior:
        if CONFIRM.fullmatch(words):
            found, amount = [prior[0]], prior[1]
            answering = True
        elif amount is not None and (COUNTER.search(words) or AMOUNT.fullmatch(words)):
            found = [prior[0]]
            answering = True
    if not found:
        return None
    if ((not answering and not DIRECT.search(words)) or NEGATED.search(words) or INDIRECT.search(words)
            or re.search(r"\b(?:unless|might|maybe|if (?!i (?:pay|give|offer) you))\b",words)
            or re.search(r"""["“”]|(?:^|\s)'[^']+'""", words)):
        return Decision("We can talk about it. I'll leave things as they are.")
    if len(found) != 1:
        return Decision("One agreement at a time. Which are you asking for?")
    kind = found[0]
    if kind in ("treat","repair") and (re.search(r"\b(?:can i|i (?:will|can|want to)|i'll) (?:heal|treat|mend|repair|fix|patch)\b",words)
            or re.search(r"\b(?:disease|vampirism|poison|curse|sword|weapon|shield for|and (?:my|his|her|their))\b",words)):
        return Decision("I could only tend to your wounds." if kind == "treat" else "I could only mend a piece of armor you're wearing.")
    if kind == "gather":
        if problem:
            return Decision(problem)
        if answering:
            current = context["resources"].get(prior[2]) if context else None
            if not current or not 1 <= prior[3] <= current.quantity:
                return Decision("I can no longer collect that ingredient in the quantity we discussed.")
            resource = Resource(current.id,current.name,prior[3])
    if kind == "repair" and answering and (not context or prior[2] != context["repair"]):
        return Decision("That was a different piece of armor. Show me what needs mending now.")
    if answering and kind == "undress" and prior[2] and (not context or prior[2] != context["target"]):
        return Decision("That was a different garment. Ask me about what I'm wearing now.")
    single = re.search(ONE_GARMENT, words)
    plural = kind == "undress" and not single and re.search(r"\b(?:clothes|clothing|undress)\b",words)
    if plural and context and "change_clothes" in context["available"]:
        kind = "change_clothes"
    if context is None or kind not in context["available"]:
        return Decision({"hire":"I can't come with you just now.", "dismiss":"I'm under no hire agreement I can end here.",
                         "dispatch":"I can't go scouting from here.", "dice":"I can't play a round here.",
                         "gather":"I can't gather that here.","treat":"I can't treat your wounds just now.",
                         "repair":"I can't mend a piece of your worn armor just now.",
                         "undress":"I'll keep what I'm wearing. Keep your gold.",
                         "change_clothes":"I'll keep what I'm wearing. Keep your gold."}[kind])
    if amount == -1 or re.search(r"\b(?:more than|less than|at least|at most|up to|about|around|between)\s+(?:\d|"+NUMBER+r"\b)", words):
        return Decision("Name one exact amount of gold before we agree.")
    if SENSITIVE.search(words) or (kind == "dispatch" and REMOTE.search(words)):
        return Decision("I could scout nearby and come back." if kind == "dispatch" else "I won't agree to those terms.")
    if kind == "dismiss":
        if amount:
            return Decision("We can part without a fee. Is that what you want?", kind, 0, "quoted")
        if "guard" in context["available"] and not (answering and CONFIRM.fullmatch(words)):
            return Decision("Take back anything you want from Companion Share before we part. Dismiss me now?",
                            kind, 0, "quoted")
        return Decision("Agreed. We can part ways here.", kind, 0, "accepted")
    if kind == "repair" and not context["repair"]:
        return Decision("Show me the damaged piece of armor you're wearing.")
    previously_agreed = answering and prior[:2] == (kind, amount)
    minimum, refusal = _terms(kind, npc, relationship["psreal_disposition"], relationship["rapport"])
    if refusal:
        return Decision(refusal)
    if kind == "dice" and amount is not None and (amount > context["npc_gold"] or amount > context["gold"]):
        return Decision("We both need to be able to cover the stake. We can play for nothing.", kind, 0, "quoted")
    if previously_agreed:
        minimum = 0
    quoted = minimum if amount is None else amount
    repair_name = context["repair_name"] if kind == "repair" else ""
    narrow_scope = ((kind == "undress" and not single and re.search(r"\b(?:clothes|clothing|undress|pants|trousers)\b",words))
                    or (kind == "gather" and not resource.explicit_quantity)
                    or (kind == "dispatch" and not re.search(r"\b(?:scout|scouting|patrol)\b",words) and not previously_agreed)
                    or (kind == "hire" and re.search(r"\bhire you to (?!follow|guard|escort|accompany|travel)\w+",words)))
    if PRICE_QUESTION.search(words) or narrow_scope or (amount is None and minimum) or (amount == 0 and minimum):
        return quote(kind,quoted or minimum,consider=True,usual_fee=minimum,resource=resource,repair_name=repair_name)
    if quoted > context["gold"]:
        return Decision("You haven't enough gold for that bargain.")
    if kind == "gather":
        spoken = f"I'll collect {resource.terms()} nearby and bring it back for {quoted} gold."
    else:
        spoken = {"hire":f"I'll travel with you for {quoted} gold.",
                     "undress":f"For {quoted} gold, I'll remove one outer garment.",
                     "change_clothes":f"For {quoted} gold, I'll put away my ordinary clothes. I keep my armor and jewelry.",
                     "dispatch":f"I'll scout the area and return for {quoted} gold." if quoted else "I'll scout nearby and come back.",
                  "treat":f"For {quoted} gold I'll tend to your wounds.",
                  "repair":f"For {quoted} gold I'll mend your {repair_name}." if repair_name else
                           f"For {quoted} gold I'll mend the damaged piece of armor you're wearing.",
                  "dice":f"Agreed. One round, {quoted} gold each." if quoted else "One round for the pleasure of it, then."}[kind]
    return Decision(spoken,kind,quoted,"accepted",not previously_agreed,minimum,resource,repair_name)


def quote(kind, gold, consider=False, usual_fee=0, resource=None, repair_name=""):
    terms = f"{gold} gold" if gold else "no gold"
    lines = {"hire":f"For {terms}, I'll accompany you. Do we have a deal?",
             "undress":f"For {terms}, I'd take off one outer garment. Agreed?",
             "change_clothes":f"For {terms}, I'd put away my ordinary clothes and keep my armor and jewelry. Agreed?",
             "dispatch":f"For {terms}, I'd scout nearby and return. Does that suit you?",
             "treat":f"For {terms}, I'll treat your wounds. Agreed?",
             "repair":f"For {terms}, I'll mend your {repair_name}. Agreed?" if repair_name else
                      f"For {terms}, I'll mend one damaged piece of worn armor. Agreed?",
             "dice":f"I'd play one round for {terms}. Shall we roll?"}
    line = f"For {terms}, I'll gather {resource.terms()} and bring it back. Agreed?" if kind == "gather" else lines[kind]
    return Decision(line,kind,gold,"quoted",consider,usual_fee,resource,repair_name)


CHOICES = {
    "choice": ("accept","refuse","counter"),
    "price": ("base","higher","double"),
    "reason": ("none","duty","risk","trust","privacy","stake","time"),
}
MODEL_SCHEMA = {"type":"object", "properties":{key:{"type":"string","enum":list(values)} for key,values in CHOICES.items()},
                "required":list(CHOICES), "additionalProperties":False}


def weigh(offer, answer, context):
    choice, scale, reason = answer
    if any(value not in allowed for value,allowed in zip(answer,CHOICES.values())):
        raise ValueError("The NPC returned an invalid decision.")
    if choice == "accept":
        return offer
    if choice == "refuse":
        return Decision({"none":"No. I'll pass this time.", "duty":"I have duties here. Find someone else.",
                         "risk":"That sounds too risky for me.", "trust":"I'd want to know you better first.",
                         "privacy":"That's a private matter. My answer is no.", "stake":"I'd rather keep my coin.",
                         "time":"I can't spare the time for that."}[reason])
    if offer.kind == "dice":
        stake = min(offer.gold//2,context["gold"],context["npc_gold"])
    else:
        base = max(offer.gold,offer.usual_fee)
        stake = min(10000, {"base":max(5,base), "higher":max(10,base+max(5,base//2)),
                            "double":max(15,base*2)}[scale])
    return quote(offer.kind,stake,resource=offer.resource,repair_name=offer.repair_name)


def advertised(action, context):
    if not context or action["kind"] not in context["available"]:
        return False
    if action["kind"] == "gather":
        resource = context["resources"].get(action["resource_id"])
        return resource is not None and resource.quantity >= action["quantity"]
    if action["kind"] == "repair":
        return action.get("repair_id") == context["repair"]
    if action["kind"] == "guard":
        op, _, target = action["order"].partition(":")
        return op not in ("post", "forget") or target in context["posts"]
    return True
