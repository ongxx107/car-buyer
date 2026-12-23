/**
 * Incremental parser for Server-Sent Events.
 *
 * `EventSource` only supports GET, and a turn is started with a POST, so the stream
 * is read from `fetch` and parsed here. Network chunks split the text at arbitrary
 * points, so the parser keeps whatever follows the last complete event.
 */

export interface ServerEvent {
  name: string;
  data: string;
}

export function createSseParser(onEvent: (event: ServerEvent) => void) {
  let buffer = "";

  function dispatch(block: string) {
    let name = "message";
    const data: string[] = [];
    for (const line of block.split("\n")) {
      if (line === "" || line.startsWith(":")) continue; // blank or comment (keep-alive)
      const colon = line.indexOf(":");
      const field = colon === -1 ? line : line.slice(0, colon);
      let value = colon === -1 ? "" : line.slice(colon + 1);
      if (value.startsWith(" ")) value = value.slice(1);
      if (field === "event") name = value;
      else if (field === "data") data.push(value);
    }
    if (data.length > 0) onEvent({ name, data: data.join("\n") });
  }

  return {
    /** Feed the next chunk of decoded text. */
    push(chunk: string) {
      buffer = (buffer + chunk).replace(/\r\n?/g, "\n");
      let boundary = buffer.indexOf("\n\n");
      while (boundary !== -1) {
        dispatch(buffer.slice(0, boundary));
        buffer = buffer.slice(boundary + 2);
        boundary = buffer.indexOf("\n\n");
      }
    },
    /** The stream ended: an event that was never terminated is incomplete and dropped. */
    end() {
      buffer = "";
    },
  };
}
