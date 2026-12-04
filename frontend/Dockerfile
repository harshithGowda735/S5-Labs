# S5 Frontend Dockerfile (React / TypeScript / Vite)
# Note: Requires frontend/package.json (scaffolded in Phase 9, task P9-001).

FROM node:20-alpine

WORKDIR /app

COPY package.json* package-lock.json* ./
RUN if [ -f package.json ]; then npm ci; fi

COPY . .

EXPOSE 5173

CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0", "--port", "5173"]
