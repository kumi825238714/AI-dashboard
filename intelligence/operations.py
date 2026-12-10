"""Local-only workbench routes. Each module uses the caller's database transaction."""
from . import ops_costs, ops_ads, ops_accounts, ops_plans, ops_takes, ops_fusion, ops_favorites, ops_audio, ops_optics, ops_industry, ops_script_library
from .store import stamp

MODULES = {
    ops_ads: ('adPotential', 'adBudget', 'adStrategy', 'adExecution', 'adReview'),
    ops_accounts: ('ownAccounts', 'accountForecast'),
    ops_plans: ('editPlan', 'shootPlan'),
    ops_takes: ('takes',),
    ops_fusion: ('motionRef', 'fusion'),
    ops_favorites: ('scriptFavorites',),
    ops_audio: ('voiceAnalysis', 'musicAnalysis'),
    ops_optics: ('motion', 'lighting'),
    ops_industry: ('industries',),
    ops_costs: ("videoCost", "adCost", "roi"),
    ops_script_library: ('scripts',),
}
ROUTES = {key: module for module, keys in MODULES.items() for key in keys}
ASSETS = {"/operations.js", "/operations.css", "/manual_library.js"} | {"/"+m.__name__.split(".")[-1]+".js" for m in MODULES}


def initialize(c):
    for module in MODULES:
        c.executescript(module.SCHEMA)


def handle(store, method, path, query, data, role):
    page = path.removeprefix("/api/ops/")
    if page=='manualLibrary':
        from . import reference_schedule
        if method=='GET':
            with store.connect() as c:
                c.execute('PRAGMA query_only=ON')
                c.execute('BEGIN')
                return reference_schedule.read(c,'manual',query)
        if method=='POST' and not query:
            result=reference_schedule.write(store,'manual',data,role)
            with store.tx() as c:
                c.execute('INSERT INTO audit(at,role,action,resource) VALUES(?,?,?,?)',(stamp(),role,method,path))
            return result
        raise ValueError('无效的手动库请求')
    if page == 'scriptLibrary':
        page = 'scripts'
    module = ROUTES.get(page)
    if module is None or method not in ("GET", "POST"):
        raise LookupError()
    if method == "GET":
        if role == "viewer" and module is ops_costs:
            return {"private":True,"items":[]}
        if any(len(values) != 1 for values in query.values()):
            raise ValueError("筛选条件不能重复")
        with store.connect() as c:
            c.execute("PRAGMA query_only=ON")
            c.execute("BEGIN")
            return module.read(c, page, {k:v[0] for k,v in query.items()}, role)
    if role == "viewer" or (module is ops_costs and role != "admin"):
        raise PermissionError("当前角色无权修改这些记录")
    if query:
        raise ValueError("写入参数请使用 JSON")
    if module is ops_fusion and page == "fusion" and hasattr(module, "handle_store"):
        return module.handle_store(store, page, data, role)
    with store.tx() as c:
        result = module.write(c, page, data, role)
        c.execute("INSERT INTO audit(at,role,action,resource) VALUES(?,?,?,?)",
                  (stamp(), role, method, path))
        return result
