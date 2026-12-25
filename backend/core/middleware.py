class PrivateAPICacheMiddleware:
    """Keep business and authentication data out of intermediary/browser HTTP caches."""
    def __init__(self,get_response):self.get_response=get_response
    def __call__(self,request):
        response=self.get_response(request)
        if request.path.startswith("/api/") and request.path not in ("/api/health/","/api/logo/","/api/manifest/"):
            response["Cache-Control"]="private, no-store"
        return response
