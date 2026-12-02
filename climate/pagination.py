from rest_framework.pagination import PageNumberPagination


class StandardPagination(PageNumberPagination):
    """Page-number pagination; clients may ask for up to 5000 rows per page."""

    page_size = 200
    page_size_query_param = "page_size"
    max_page_size = 5000
