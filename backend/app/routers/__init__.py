"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from app.routers import publicity, resource, cross_module

# publicity 必须排在 resource 之前：它包含 /api/threat_assessment/publicity-bases
# 这类静态两段路径，否则会被资源路由的 /api/{module}/{entry_id}(int) 抢先匹配。
ROUTERS = [publicity, resource, cross_module]
