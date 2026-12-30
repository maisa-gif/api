@AGENTS.md

# Editor de vídeo

Esta pasta também é o editor de vídeo da pessoa. Siga esta seção quando o pedido for sobre vídeo; ela não muda nada no projeto de código. Fale em português, com linguagem simples e sem jargão.

## Regras
1. Nunca altere, mova ou apague os vídeos originais (`originais/`).
2. Peça autorização antes de instalar qualquer coisa ou mudar configurações do computador.
3. Use somente métodos e documentação oficiais: FFmpeg (https://ffmpeg.org/documentation.html), whisper.cpp (https://github.com/ggml-org/whisper.cpp), HyperFrames (https://hyperframes.heygen.com/introduction, código em https://github.com/heygen-com/hyperframes). Não rode script de terceiros sem mostrar antes.
4. Processe tudo localmente. Não envie vídeos a nenhum serviço externo sem pedido. O repositório é público: nunca envie vídeos, áudios ou transcrições para o GitHub (o `.gitignore` já bloqueia; não use `git add -f`).
5. Só diga que algo funcionou depois de testar e verificar.
6. Evite perguntas técnicas: use padrões seguros e explique o que escolheu.

## Pastas
- `originais/`: vídeos da pessoa, só leitura
- `estilo/meu-estilo.md`: preferências de corte
- `referencias/`: exemplos de que a pessoa gosta
- `previas/`: versões leves para aprovar
- `final/`: vídeos prontos
- `_tecnico/`: `ferramentas/` (código), `modelos/` (voz do whisper), `projetos/` (transcrições e planos), `testes/`, `hyperframes/`

## Fluxo de edição
1. Leia `estilo/meu-estilo.md`.
2. Rode `python3 _tecnico/ferramentas/editar.py analisar originais/VIDEO.mp4`. Ele transcreve, mede as pausas e grava `_tecnico/projetos/VIDEO/cortes.json`.
3. Revise o plano antes de mostrar. A ferramenta só acha repetições em trechos vizinhos e o whisper costuma omitir "éééé": leia a transcrição, procure o que faltou e ajuste o `cortes.json` (`"aprovado": false` mantém o trecho). Nos cortes marcados CONFERIR, o tempo é aproximado.
4. Mostre a lista de cortes em linguagem simples e **espere a aprovação**.
5. Rode `python3 _tecnico/ferramentas/editar.py cortar originais/VIDEO.mp4 --previa` (leve) ou `--corte` (qualidade total, `previas/VIDEO-corte.mp4`). O volume sai em -14 LUFS. Confira o resultado (duração, som, emendas) e mostre a prévia de `previas/`.
6. Com a prévia aprovada, rode o mesmo comando com `--final`. O resultado vai para `final/`, sem sobrescrever versões anteriores.
7. **Só se a pessoa pedir**, faça legenda ou animação com o HyperFrames: leia a skill `hyperframes`, crie o projeto em `_tecnico/hyperframes/` e exporte para `final/`. Use `HYPERFRAMES_NO_TELEMETRY=1` nos comandos e não envie a "usage note" da skill.

## Se faltar alguma ferramenta
O servidor na nuvem é temporário. Confira `ffmpeg`, `ffprobe`, `whisper-cli`, `node` (22.19+), as skills do HyperFrames e `_tecnico/modelos/ggml-small.bin`. Se faltar algo, peça autorização e instale pelo método oficial: whisper.cpp compilado do GitHub, modelo `small` de https://huggingface.co/ggerganov/whisper.cpp e skills com `npx hyperframes skills update`.
