"""Adaptador de TTS en paralelo por oración.

El `tts.StreamAdapter` integrado de LiveKit ya corta el texto entrante del LLM en
oraciones mediante un tokenizador y envía cada oración a `synthesize()`. Sin embargo,
lo hace en serie — el `synthesize()` de la oración N+1 solo comienza después de que
llegó cada fotograma de audio de la oración N. Con un TTS limitado por la red como
Gemini 3.1 Flash TTS, que tiene una latencia de primer byte de varios cientos de
milisegundos por solicitud, la segunda mitad de una respuesta de varias oraciones
queda esperando en la red en lugar de prepararse en segundo plano.

Este adaptador es un reemplazo directo que lanza las llamadas a `synthesize()`
de forma concurrente apenas se detecta un límite de oración (limitado a
`max_parallel` solicitudes en curso). Los fotogramas de audio se siguen emitiendo en el
orden original de las oraciones — cada oración tiene su propia cola interna, y el
consumidor las vacía secuencialmente — así que el oyente no percibe reordenamiento.

Efecto neto: la oración 2 se sintetiza mientras la oración 1 aún suena
por los altavoces. El tiempo al primer audio no cambia (sigue limitado por el
primer fragmento de la oración 1); el tiempo hasta el fin del enunciado se reduce en aproximadamente la
latencia por solicitud × (N-1) para una respuesta de N oraciones.
"""

from __future__ import annotations

import asyncio
from typing import ClassVar

from livekit.agents import tokenize, utils
from livekit.agents.tts import TTS
from livekit.agents.tts.stream_adapter import StreamAdapter, StreamAdapterWrapper
from livekit.agents.tts.tts import AudioEmitter
from livekit.agents.types import (
    DEFAULT_API_CONNECT_OPTIONS,
    NOT_GIVEN,
    APIConnectOptions,
    NotGivenOr,
)


class ParallelSentenceStreamAdapter(StreamAdapter):
    def __init__(
        self,
        *,
        tts: TTS,
        sentence_tokenizer: NotGivenOr[tokenize.SentenceTokenizer] = NOT_GIVEN,
        max_parallel: int = 4,
    ) -> None:
        super().__init__(tts=tts, sentence_tokenizer=sentence_tokenizer)
        self._max_parallel = max_parallel

    def stream(
        self, *, conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS
    ) -> "_ParallelStreamWrapper":
        return _ParallelStreamWrapper(
            tts=self,
            conn_options=conn_options,
            max_parallel=self._max_parallel,
        )


class _ParallelStreamWrapper(StreamAdapterWrapper):
    _tts_request_span_name: ClassVar[str] = "parallel_sentence_tts_stream"

    def __init__(
        self,
        *,
        tts: ParallelSentenceStreamAdapter,
        conn_options: APIConnectOptions,
        max_parallel: int,
    ) -> None:
        super().__init__(tts=tts, conn_options=conn_options)
        self._sem = asyncio.Semaphore(max_parallel)

    async def _run(self, output_emitter: AudioEmitter) -> None:
        from livekit.agents.voice.io import TimedString

        sent_stream = self._tts._sentence_tokenizer.stream()

        request_id = utils.shortuuid()
        output_emitter.initialize(
            request_id=request_id,
            sample_rate=self._tts.sample_rate,
            num_channels=self._tts.num_channels,
            mime_type="audio/pcm",
            stream=True,
        )
        segment_id = utils.shortuuid()
        output_emitter.start_segment(segment_id=segment_id)

        # FIFO de pares (token, frame_queue) en curso. El productor encola un
        # par en el momento en que se detecta un límite de oración e inicia la
        # síntesis en segundo plano; el consumidor vacía los pares en orden para que
        # los fotogramas de audio se emitan en el orden original de las oraciones.
        ordered_q: asyncio.Queue = asyncio.Queue()

        async def _forward_input() -> None:
            async for data in self._input_ch:
                if isinstance(data, self._FlushSentinel):
                    sent_stream.flush()
                    continue
                sent_stream.push_text(data)
            sent_stream.end_input()

        async def _synth_one(text: str, frame_q: asyncio.Queue) -> None:
            try:
                async with self._sem:
                    async with self._tts._wrapped_tts.synthesize(
                        text, conn_options=self._wrapped_tts_conn_options
                    ) as tts_stream:
                        async for audio in tts_stream:
                            await frame_q.put(audio)
            finally:
                await frame_q.put(None)  # sentinel

        async def _producer() -> None:
            try:
                async for ev in sent_stream:
                    if not (text := ev.token.strip()):
                        continue
                    frame_q: asyncio.Queue = asyncio.Queue()
                    asyncio.create_task(_synth_one(text, frame_q))
                    await ordered_q.put((ev.token, frame_q))
            finally:
                await ordered_q.put(None)  # sentinel

        async def _consumer() -> None:
            duration = 0.0
            while True:
                item = await ordered_q.get()
                if item is None:
                    break
                token, frame_q = item
                output_emitter.push_timed_transcript(
                    TimedString(text=token, start_time=duration)
                )
                while True:
                    audio = await frame_q.get()
                    if audio is None:
                        break
                    output_emitter.push(audio.frame.data.tobytes())
                    duration += audio.frame.duration
                output_emitter.flush()

        tasks = [
            asyncio.create_task(_forward_input()),
            asyncio.create_task(_producer()),
            asyncio.create_task(_consumer()),
        ]
        try:
            await asyncio.gather(*tasks)
        finally:
            await sent_stream.aclose()
            await utils.aio.cancel_and_wait(*tasks)
