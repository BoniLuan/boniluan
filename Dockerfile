FROM nginx:1.30.6-alpine@sha256:47928bf67eb62a1863cb08d9ecb52d3e704304ba614eaee17884204677702951

COPY nginx/default.conf /etc/nginx/conf.d/default.conf
COPY nginx/vigil.conf /etc/nginx/conf.d/vigil.conf
COPY nginx/relay.conf /etc/nginx/conf.d/relay.conf
COPY nginx/lume.conf /etc/nginx/conf.d/lume.conf
COPY public /usr/share/nginx/html

EXPOSE 8080
