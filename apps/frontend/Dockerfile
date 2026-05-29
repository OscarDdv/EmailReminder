FROM nginx:1.27-alpine

COPY index.html /usr/share/nginx/html/index.html
COPY nginx.conf /etc/nginx/templates/default.conf.template

ENV BACKEND_URL_RUNTIME=http://localhost:8000
ENV BACKEND_HOST=localhost
ENV NGINX_ENVSUBST_FILTER="BACKEND_URL_RUNTIME|BACKEND_HOST"

EXPOSE 80
