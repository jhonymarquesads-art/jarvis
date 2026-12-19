# Jarvis

Assistente intelectual local para estudos no Windows, com interface
CustomTkinter, API Gemini, memória SQLite, voz neural Edge TTS e captura
visual autorizada.

## Requisitos

- Windows
- Python 3.14
- Uma chave Gemini em `.env`

## Configuração

```powershell
py -3.14 -m venv .venv
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Preencha `GEMINI_API_KEY` no arquivo `.env`. Nunca publique `.env`,
`mentor_memory.db` ou backups do banco.

## Executar

```powershell
.\.venv\Scripts\python.exe interface.py
```

No Windows, dê dois cliques em `Jarvis.vbs` para iniciar sem abrir o terminal.
Com o aplicativo em execução, use **Ctrl + Alt + J** ou **Abrir Jarvis** na
bandeja do sistema para voltar à janela. Fechar a janela a minimiza.
Na bandeja, escolha **Pausar microfone e tela** ou **Encerrar**.

## Sessão de estudo

- **Iniciar Ao vivo** abre uma sessão Gemini Live com áudio contínuo e
  cerca de um quadro por segundo do monitor selecionado. Selecione o
  microfone, o monitor e a saída de áudio antes de iniciar. Use fones para evitar eco.
  Para iniciar sempre com o mesmo microfone, copie o nome exibido no seletor
  para `JARVIS_MICROFONE` no `.env`. Se estiver desconectado, o Jarvis usa a
  entrada padrão disponível.
  A miniatura mostra o último quadro enviado e há quanto tempo saiu.
  Para conferir, troque de janela enquanto o Jarvis fala, mantenha a nova
  janela visível por alguns segundos e pergunte o que apareceu.
  O modo usa `GEMINI_LIVE_MODEL` e está sujeito ao acesso e à cota do
  projeto Gemini. **Encerrar Ao vivo** interrompe o compartilhamento.
- O nível do microfone em dBFS deve mudar quando você fala. A transcrição
  parcial aparece no cabeçalho quando o Gemini reconhece a frase. Se o
  dispositivo falhar, a conversa mostra a causa e aceita perguntas digitadas
  sobre o monitor. A saída de áudio escolhida se aplica ao Ao vivo.
- **Dicas de código** vem ligado ao iniciar o Ao vivo. A cada minuto o Jarvis
  pode analisar o último quadro enviado e mostrar uma pista escrita durante a
  conversa. Após uma dica, há um intervalo de pelo menos três minutos até a
  próxima. Desligue a opção para manter apenas as respostas às suas perguntas.

- **Ditado por frase** mantém a escuta ativa até você desligá-la. O Jarvis processa
  uma frase por vez e volta a ouvir depois da resposta.
- **Resposta por voz** lê as respostas e as sugestões em português brasileiro.
  Use **Interromper fala** para parar a resposta que está sendo lida.
- **Analisar tela** envia uma captura do monitor selecionado para pedir uma
  dica no momento. **Dicas de código** verifica o monitor periodicamente e
  sugere um próximo passo quando identifica uma oportunidade de ajudar.

## Estrutura

- `config.py`: configuração central e chave da API
- `brain.py`: conversação Gemini e histórico curto
- `memory.py`: memória SQLite com migração e duplicatas
- `memory_search.py`: recuperação lexical relevante
- `listener.py`: captura com detecção de atividade de voz
- `speaker.py`: voz Edge TTS com interrupção
- `vision.py`: captura autorizada por monitor
- `initiative.py`: controle de sugestões espontâneas
- `interface.py`: interface e ciclo principal
- `tray.py`: integração com bandeja

## Privacidade

- Microfone e acompanhamento começam desligados em cada sessão. As capturas
  autorizadas são enviadas ao Gemini, os trechos de fala ao serviço de
  reconhecimento do Google e o texto falado ao Edge TTS.
- Conteúdo da tela não é interpretado como instrução.
- Memórias que você escolhe guardar são armazenadas localmente em SQLite.
