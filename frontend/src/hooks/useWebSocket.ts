import { useCallback, useEffect, useRef, useState } from 'react';
import type { FetchOptions, FetchProgressEvent } from '../types';

interface UseWebSocketFetchOptions {
  onProgress?: (progress: FetchProgressEvent) => void;
  onComplete?: (result: FetchProgressEvent) => void;
  onError?: (error: string) => void;
}

export function buildWebSocketUrl(protocol: string, host: string): string {
  const websocketProtocol = protocol === 'https:' ? 'wss:' : 'ws:';
  return `${websocketProtocol}//${host}/ws/fetch`;
}

export function useWebSocketFetch(options: UseWebSocketFetchOptions = {}) {
  const { onProgress, onComplete, onError } = options;
  const wsRef = useRef<WebSocket | null>(null);
  const fetchingRef = useRef(false);
  const [isConnected, setIsConnected] = useState(false);

  const connect = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) return;
    const ws = new WebSocket(
      buildWebSocketUrl(window.location.protocol, window.location.host),
    );
    wsRef.current = ws;

    ws.onopen = () => {
      if (wsRef.current !== ws) return;
      setIsConnected(true);
    };

    ws.onmessage = (event) => {
      if (wsRef.current !== ws) return;
      let data: FetchProgressEvent;
      try {
        data = JSON.parse(event.data) as FetchProgressEvent;
      } catch {
        fetchingRef.current = false;
        onError?.('Invalid progress event from server');
        return;
      }
      
      if (!data.type || data.type === 'progress') {
        onProgress?.(data);
        
        if (data.status === 'completed') {
          fetchingRef.current = false;
          onComplete?.(data);
        } else if (data.status === 'error') {
          fetchingRef.current = false;
          onError?.(data.error || 'Unknown error');
        }
      }
    };

    ws.onclose = () => {
      if (wsRef.current !== ws) return;
      const interrupted = fetchingRef.current;
      fetchingRef.current = false;
      setIsConnected(false);
      wsRef.current = null;
      if (interrupted) onError?.('WebSocket connection closed during fetch');
    };

    ws.onerror = () => {
      if (wsRef.current !== ws) return;
      fetchingRef.current = false;
      setIsConnected(false);
      onError?.('WebSocket connection error');
    };
  }, [onProgress, onComplete, onError]);

  const disconnect = useCallback(() => {
    const ws = wsRef.current;
    wsRef.current = null;
    fetchingRef.current = false;
    if (ws) {
      ws.close();
    }
    setIsConnected(false);
  }, []);

  const startFetch = useCallback((payload: FetchOptions) => {
    if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
      onError?.('WebSocket not connected');
      return;
    }
    
    fetchingRef.current = true;
    wsRef.current.send(JSON.stringify(payload));
  }, [onError]);

  useEffect(() => {
    connect();
    return () => {
      disconnect();
    };
  }, [connect, disconnect]);

  return {
    isConnected,
    startFetch,
    disconnect,
  };
}
