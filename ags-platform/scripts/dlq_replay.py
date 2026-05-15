import argparse
import json
import logging
import sys

from celery import Celery
from kombu import Connection, Exchange, Queue

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("dlq-replay")

def get_celery_app(broker_url):
    return Celery("ags_admin", broker=broker_url)

def inspect_dlq(broker_url, queue_name):
    """List messages in the DLQ without consuming them."""
    with Connection(broker_url) as conn:
        queue = conn.SimpleQueue(queue_name)
        count = queue.qsize()
        logger.info(f"DLQ {queue_name} size: {count}")
        
        # We can't easily peek without consuming in SimpleQueue, 
        # so we'll just report the size.
        return count

def replay_messages(broker_url, dlq_name, target_queue, limit=None):
    """Move messages from DLQ back to the target queue."""
    app = get_celery_app(broker_url)
    count = 0
    
    with Connection(broker_url) as conn:
        dlq = conn.SimpleQueue(dlq_name)
        while True:
            if limit and count >= limit:
                break
            
            try:
                message = dlq.get(block=False, timeout=1)
                payload = message.payload
                headers = message.headers
                
                logger.info(f"Replaying message {count+1}: {payload.get('task')}")
                
                # Re-publish to target queue
                app.send_task(
                    payload['task'],
                    args=payload['args'],
                    kwargs=payload['kwargs'],
                    queue=target_queue,
                    headers=headers
                )
                
                message.ack()
                count += 1
            except Exception:
                # Queue empty
                break
                
    logger.info(f"Successfully replayed {count} messages from {dlq_name} to {target_queue}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="AGS DLQ Operational Tool")
    parser.add_argument("--broker", required=True, help="Celery broker URL")
    parser.add_argument("--action", choices=["inspect", "replay"], required=True)
    parser.add_argument("--dlq", required=True, help="DLQ name (e.g. ags.scan.dlq)")
    parser.add_argument("--target", help="Target queue for replay")
    parser.add_argument("--limit", type=int, help="Max messages to replay")

    args = parser.parse_args()

    if args.action == "inspect":
        inspect_dlq(args.broker, args.dlq)
    elif args.action == "replay":
        if not args.target:
            print("Error: --target is required for replay action")
            sys.exit(1)
        replay_messages(args.broker, args.dlq, args.target, args.limit)
