class SessionAuth:
    def __call__(self, request):
        return request.user if request.user.is_authenticated else None
