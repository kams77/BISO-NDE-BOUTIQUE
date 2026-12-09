package cd.bisondeboutique.livbnb

import android.content.ContentProvider
import android.content.ContentValues
import android.content.Context
import android.database.Cursor
import android.database.MatrixCursor
import android.net.Uri
import android.os.ParcelFileDescriptor
import android.provider.OpenableColumns
import java.io.File

/**
 * Partage d'un fichier temporaire avec l'application Appareil photo (photo de remise du colis).
 * Seuls les fichiers du dossier cache/photos de LivBNB sont accessibles, et seulement avec l'autorisation donnée à l'appel.
 */
class PhotoProvider : ContentProvider() {
    companion object {
        fun dir(ctx: Context): File = File(ctx.cacheDir, "photos").apply { mkdirs() }

        fun uriFor(ctx: Context, f: File): Uri = Uri.Builder().scheme("content").authority("${ctx.packageName}.photos").appendPath(f.name).build()

        fun fileFor(ctx: Context, uri: Uri): File? {
            val name = uri.lastPathSegment ?: return null
            if (name.contains('/') || name.contains("..")) return null
            return File(dir(ctx), name)
        }
    }

    override fun onCreate(): Boolean = true

    override fun openFile(uri: Uri, mode: String): ParcelFileDescriptor? {
        val f = fileFor(context ?: return null, uri) ?: return null
        return ParcelFileDescriptor.open(f, ParcelFileDescriptor.parseMode(mode))
    }

    override fun query(uri: Uri, projection: Array<out String>?, selection: String?, selectionArgs: Array<out String>?, sortOrder: String?): Cursor? {
        val f = fileFor(context ?: return null, uri) ?: return null
        return MatrixCursor(arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE)).apply { addRow(arrayOf<Any>(f.name, f.length())) }
    }

    override fun getType(uri: Uri): String = "image/jpeg"
    override fun insert(uri: Uri, values: ContentValues?): Uri? = null
    override fun delete(uri: Uri, selection: String?, selectionArgs: Array<out String>?): Int = 0
    override fun update(uri: Uri, values: ContentValues?, selection: String?, selectionArgs: Array<out String>?): Int = 0
}
