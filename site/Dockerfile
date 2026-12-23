# Static site for crust.lean.trading. Built from /site (Railway rootDirectory).
# A Dockerfile in the root directory takes precedence over Railpack.
FROM nginx:1.27-alpine
COPY . /usr/share/nginx/html
RUN mv /usr/share/nginx/html/nginx.conf.template /etc/nginx/templates/default.conf.template \
 && rm -f /usr/share/nginx/html/Dockerfile
