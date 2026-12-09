"""WhatsApp Cloud API MVP. Isolated from the shop UI and the catalogue schema.

A shopkeeper sends a voice note to the Bill Bolo number. This package verifies
the webhook, transcribes with the existing speech-to-text provider, prices the
bill with the existing parser and GST code, asks at most two follow-up
questions, and replies with a text summary plus a PDF.
"""
