# translation_server.py - With Persistent Database Cache
from aiohttp import web
import aiohttp_cors
from google import genai
from google.genai import types
import os
from dotenv import load_dotenv
import asyncio
from typing import Dict, List, Optional
import traceback
import sqlite3
import hashlib
import json
from datetime import datetime
import aiosqlite

load_dotenv()

# Create client
client = genai.Client(api_key=os.getenv('GEMINI_API_KEY'))

# Database path
DB_PATH = os.getenv('TRANSLATION_DB_PATH', 'translations.db')

# In-memory cache for fast lookups
memory_cache: Dict[str, str] = {}

# Statistics
stats = {
    'total_requests': 0,
    'cache_hits': 0,
    'cache_misses': 0,
    'db_hits': 0,
    'db_misses': 0,
    'total_translations': 0,
    'errors': 0
}

# Database initialization
async def init_database():
    """Initialize SQLite database with translations table"""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute('''
            CREATE TABLE IF NOT EXISTS translations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_text TEXT NOT NULL,
                source_hash TEXT UNIQUE NOT NULL,
                translated_text TEXT NOT NULL,
                source_language TEXT DEFAULT 'en',
                target_language TEXT DEFAULT 'es',
                model TEXT DEFAULT 'gemini-2.5-flash',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                access_count INTEGER DEFAULT 1,
                last_accessed TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Create indexes for fast lookups
        await db.execute('''
            CREATE INDEX IF NOT EXISTS idx_source_hash 
            ON translations(source_hash)
        ''')
        
        await db.execute('''
            CREATE INDEX IF NOT EXISTS idx_last_accessed 
            ON translations(last_accessed DESC)
        ''')
        
        await db.commit()
        print(f"✅ Database initialized: {DB_PATH}")

def get_text_hash(text: str) -> str:
    """Generate hash for text to use as cache key"""
    return hashlib.sha256(text.encode('utf-8')).hexdigest()

async def get_from_cache(text: str) -> Optional[str]:
    """Get translation from memory cache or database"""
    # Check memory cache first
    if text in memory_cache:
        stats['cache_hits'] += 1
        print(f"✓ Memory cache hit: {text[:50]}...")
        return memory_cache[text]
    
    # Check database
    text_hash = get_text_hash(text)
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            'SELECT translated_text, access_count FROM translations WHERE source_hash = ?',
            (text_hash,)
        ) as cursor:
            row = await cursor.fetchone()
            
            if row:
                translated_text, access_count = row
                stats['db_hits'] += 1
                print(f"✓ DB cache hit: {text[:50]}... (accessed {access_count} times)")
                
                # Update access statistics
                await db.execute('''
                    UPDATE translations 
                    SET access_count = access_count + 1,
                        last_accessed = CURRENT_TIMESTAMP
                    WHERE source_hash = ?
                ''', (text_hash,))
                await db.commit()
                
                # Store in memory cache for faster future access
                memory_cache[text] = translated_text
                
                return translated_text
            else:
                stats['db_misses'] += 1
                return None

async def save_to_cache(text: str, translated_text: str, model: str = 'gemini-2.5-flash'):
    """Save translation to both memory cache and database"""
    # Save to memory cache
    memory_cache[text] = translated_text
    
    # Save to database
    text_hash = get_text_hash(text)
    async with aiosqlite.connect(DB_PATH) as db:
        try:
            await db.execute('''
                INSERT INTO translations 
                (source_text, source_hash, translated_text, model)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(source_hash) DO UPDATE SET
                    translated_text = excluded.translated_text,
                    updated_at = CURRENT_TIMESTAMP,
                    access_count = access_count + 1,
                    last_accessed = CURRENT_TIMESTAMP
            ''', (text, text_hash, translated_text, model))
            await db.commit()
            print(f"💾 Saved to DB: {text[:40]}... -> {translated_text[:40]}...")
        except Exception as e:
            print(f"✗ DB save error: {str(e)}")

async def translate_single(text: str) -> str:
    """Translate a single text using async Gemini API"""
    text = text.strip()
    
    if not text:
        return ''
    
    # Check cache first (memory + database)
    cached = await get_from_cache(text)
    if cached:
        return cached
    
    stats['cache_misses'] += 1
    
    prompt = f"""Translate this English text to Spanish. Only provide the direct translation, nothing else.
If it's already Spanish, return it unchanged.
Keep numbers, prices, and model numbers unchanged.

Text: {text}"""
    
    try:
        response = await client.aio.models.generate_content(
            model='gemini-2.5-flash',
            contents=prompt
        )
        
        translated_text = response.text.strip()
        
        # Remove quotes if Gemini added them
        if translated_text.startswith('"') and translated_text.endswith('"'):
            translated_text = translated_text[1:-1]
        if translated_text.startswith("'") and translated_text.endswith("'"):
            translated_text = translated_text[1:-1]
        
        # Save to cache
        await save_to_cache(text, translated_text)
        stats['total_translations'] += 1
        
        print(f"✓ Translated: '{text[:40]}...' -> '{translated_text[:40]}...'")
        
        return translated_text
        
    except Exception as e:
        stats['errors'] += 1
        print(f"✗ Translation error: {str(e)}")
        traceback.print_exc()
        return text

async def translate_batch_texts(texts: List[str]) -> List[str]:
    """Translate multiple texts using async with caching"""
    translations = []
    texts_to_translate = []
    indices_to_translate = []
    
    # Check cache first (both memory and DB)
    for i, text in enumerate(texts):
        text = text.strip()
        cached = await get_from_cache(text)
        if cached:
            translations.append(cached)
        else:
            translations.append(None)
            texts_to_translate.append(text)
            indices_to_translate.append(i)
    
    # Translate uncached texts
    if texts_to_translate:
        print(f"🔄 Translating {len(texts_to_translate)} new texts...")
        
        numbered_texts = "\n".join([f"{i+1}. {text}" for i, text in enumerate(texts_to_translate)])
        
        prompt = f"""Translate these English texts to Spanish. 
Provide only the translations, numbered the same way.
Keep numbers, prices ($), and product model numbers unchanged.
If a line is already Spanish, return it unchanged.

{numbered_texts}"""
        
        try:
            response = await client.aio.models.generate_content(
                model='gemini-2.5-flash',
                contents=prompt
            )
            
            full_response = response.text.strip()
            lines = full_response.split('\n')
            new_translations = []
            
            for line in lines:
                clean_line = line.strip()
                if clean_line and len(clean_line) > 2:
                    if clean_line[0].isdigit() and '. ' in clean_line[:5]:
                        clean_line = clean_line.split('. ', 1)[1]
                    new_translations.append(clean_line.strip())
            
            # Update results and save to cache
            for i, idx in enumerate(indices_to_translate):
                if i < len(new_translations):
                    translation = new_translations[i]
                    translations[idx] = translation
                    # Save to cache (both memory and DB)
                    await save_to_cache(texts_to_translate[i], translation)
                    stats['total_translations'] += 1
                    print(f"  {i+1}. '{texts_to_translate[i][:30]}...' -> '{translation[:30]}...'")
                else:
                    translations[idx] = texts_to_translate[i]
                    
        except Exception as e:
            stats['errors'] += 1
            print(f"✗ Batch translation error: {str(e)}")
            traceback.print_exc()
            for i, idx in enumerate(indices_to_translate):
                translations[idx] = texts_to_translate[i]
    
    return translations

async def handle_translate(request):
    """Handle single translation request"""
    stats['total_requests'] += 1
    
    try:
        data = await request.json()
        text = data.get('text', '')
        
        if not text or text.strip() == '':
            return web.json_response({'translated': ''})
        
        translated = await translate_single(text)
        
        return web.json_response({'translated': translated})
    
    except Exception as e:
        stats['errors'] += 1
        print(f"✗ Error in handle_translate: {str(e)}")
        traceback.print_exc()
        return web.json_response({'error': str(e)}, status=500)

async def handle_translate_batch(request):
    """Handle batch translation request"""
    stats['total_requests'] += 1
    
    try:
        data = await request.json()
        texts = data.get('texts', [])
        
        if not texts:
            return web.json_response({'translations': []})
        
        translations = await translate_batch_texts(texts)
        
        return web.json_response({'translations': translations})
    
    except Exception as e:
        stats['errors'] += 1
        print(f"✗ Error in handle_translate_batch: {str(e)}")
        traceback.print_exc()
        return web.json_response({'error': str(e)}, status=500)

async def handle_health(request):
    """Health check endpoint"""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute('SELECT COUNT(*) FROM translations') as cursor:
            row = await cursor.fetchone()
            db_size = row[0] if row else 0
    
    return web.json_response({
        'status': 'ok',
        'stats': stats,
        'memory_cache_size': len(memory_cache),
        'db_cache_size': db_size,
        'db_path': DB_PATH
    })

async def handle_stats(request):
    """Get detailed server statistics"""
    cache_total = stats['cache_hits'] + stats['cache_misses']
    cache_hit_rate = (stats['cache_hits'] / max(cache_total, 1)) * 100
    
    db_total = stats['db_hits'] + stats['db_misses']
    db_hit_rate = (stats['db_hits'] / max(db_total, 1)) * 100
    
    # Get most accessed translations
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute('''
            SELECT source_text, translated_text, access_count, last_accessed
            FROM translations
            ORDER BY access_count DESC
            LIMIT 10
        ''') as cursor:
            top_translations = []
            async for row in cursor:
                top_translations.append({
                    'source': row[0][:50] + '...' if len(row[0]) > 50 else row[0],
                    'translated': row[1][:50] + '...' if len(row[1]) > 50 else row[1],
                    'access_count': row[2],
                    'last_accessed': row[3]
                })
        
        # Get database size
        async with db.execute('SELECT COUNT(*) FROM translations') as cursor:
            row = await cursor.fetchone()
            db_size = row[0] if row else 0
    
    return web.json_response({
        'stats': stats,
        'memory_cache_size': len(memory_cache),
        'db_cache_size': db_size,
        'cache_hit_rate': f"{cache_hit_rate:.2f}%",
        'db_hit_rate': f"{db_hit_rate:.2f}%",
        'top_translations': top_translations
    })

async def handle_clear_cache(request):
    """Clear translation cache"""
    global memory_cache
    old_memory_size = len(memory_cache)
    memory_cache = {}
    
    # Option to clear database too
    data = await request.json() if request.body_exists else {}
    clear_db = data.get('clear_database', False)
    
    db_cleared = 0
    if clear_db:
        async with aiosqlite.connect(DB_PATH) as db:
            async with db.execute('SELECT COUNT(*) FROM translations') as cursor:
                row = await cursor.fetchone()
                db_cleared = row[0] if row else 0
            await db.execute('DELETE FROM translations')
            await db.commit()
    
    # Reset stats
    global stats
    stats = {
        'total_requests': 0,
        'cache_hits': 0,
        'cache_misses': 0,
        'db_hits': 0,
        'db_misses': 0,
        'total_translations': 0,
        'errors': 0
    }
    
    return web.json_response({
        'status': 'ok',
        'memory_cleared': old_memory_size,
        'db_cleared': db_cleared if clear_db else 0,
        'message': f'Cleared {old_memory_size} memory cache entries' + 
                   (f' and {db_cleared} database entries' if clear_db else '')
    })

async def handle_export_cache(request):
    """Export cache to JSON file"""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute('''
            SELECT source_text, translated_text, access_count, created_at, last_accessed
            FROM translations
            ORDER BY access_count DESC
        ''') as cursor:
            exports = []
            async for row in cursor:
                exports.append({
                    'source': row[0],
                    'translation': row[1],
                    'access_count': row[2],
                    'created_at': row[3],
                    'last_accessed': row[4]
                })
    
    return web.json_response({
        'total_entries': len(exports),
        'translations': exports
    })

async def preload_cache():
    """Preload frequently used translations into memory"""
    async with aiosqlite.connect(DB_PATH) as db:
        # Load top 1000 most accessed translations into memory
        async with db.execute('''
            SELECT source_text, translated_text
            FROM translations
            ORDER BY access_count DESC
            LIMIT 1000
        ''') as cursor:
            count = 0
            async for row in cursor:
                memory_cache[row[0]] = row[1]
                count += 1
            
            if count > 0:
                print(f"📥 Preloaded {count} translations into memory cache")

async def init_app():
    """Initialize the application"""
    # Initialize database
    await init_database()
    
    # Preload cache
    await preload_cache()
    
    app = web.Application()
    
    # Setup CORS
    cors = aiohttp_cors.setup(app, defaults={
        "*": aiohttp_cors.ResourceOptions(
            allow_credentials=True,
            expose_headers="*",
            allow_headers="*",
            allow_methods="*"
        )
    })
    
    # Add routes
    cors.add(app.router.add_post('/translate', handle_translate))
    cors.add(app.router.add_post('/translate-batch', handle_translate_batch))
    cors.add(app.router.add_get('/health', handle_health))
    cors.add(app.router.add_get('/stats', handle_stats))
    cors.add(app.router.add_post('/clear-cache', handle_clear_cache))
    cors.add(app.router.add_get('/export-cache', handle_export_cache))
    
    return app

def main():
    """Main function to run the server"""
    print("=" * 60)
    print("🚀 Translation Server Starting (With Persistent Cache)")
    print("=" * 60)
    print(f"📡 Server: http://localhost:5000")
    print(f"💾 Database: {DB_PATH}")
    
    api_key = os.getenv('GEMINI_API_KEY')
    if api_key:
        print("🔑 API Key: loaded from environment")
    else:
        print("❌ WARNING: GEMINI_API_KEY not found! Copy .env.example to .env and set GEMINI_API_KEY.")
        return
        
    print(f"⚡ Mode: Async (google-genai)")
    print(f"🤖 Model: gemini-2.5-flash")
    print(f"🌐 CORS: Enabled for all origins")
    print(f"💾 Cache: Memory + SQLite Database")
    print("\n📊 Endpoints:")
    print("   POST /translate         - Single text translation")
    print("   POST /translate-batch   - Batch translation")
    print("   GET  /health           - Health check + cache stats")
    print("   GET  /stats            - Detailed statistics + top translations")
    print("   POST /clear-cache      - Clear cache (memory only or both)")
    print("   GET  /export-cache     - Export cache to JSON")
    print("\n✅ Server ready!\n")
    print("=" * 60)
    
    app = asyncio.run(init_app())
    web.run_app(app, host='0.0.0.0', port=5000, print=None)

if __name__ == '__main__':
    main()