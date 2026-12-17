package dev.sergiomoral.loro.data

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Encrypts and decrypts sensitive API tokens using an AES-GCM key stored in Android Keystore.
 * Encrypted payloads are prefixed with "enc:" so legacy plaintext values migrate seamlessly.
 */
object TokenCrypto {
    private const val KEYSTORE_PROVIDER = "AndroidKeyStore"
    private const val KEY_ALIAS = "loro_token_aes_key"
    private const val TRANSFORMATION = "AES/GCM/NoPadding"
    private const val PREFIX = "enc:"
    private const val IV_LENGTH_BYTES = 12
    private const val TAG_LENGTH_BITS = 128

    /** The Keystore key (not exportable); the offline chat copy (UX-8) is encrypted with it too. */
    @Synchronized  // ADR-14: two threads on first use must not each create the key
    internal fun getOrCreateKey(): SecretKey {
        val ks = KeyStore.getInstance(KEYSTORE_PROVIDER).apply { load(null) }
        (ks.getKey(KEY_ALIAS, null) as? SecretKey)?.let { return it }

        val keyGen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, KEYSTORE_PROVIDER)
        val spec = KeyGenParameterSpec.Builder(
            KEY_ALIAS,
            KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT
        )
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
            .build()
        keyGen.init(spec)
        return keyGen.generateKey()
    }

    fun encrypt(plain: String): String {
        val trimmed = plain.trim()
        if (trimmed.isEmpty()) return ""
        if (trimmed.startsWith(PREFIX)) return trimmed
        return runCatching {
            val cipher = Cipher.getInstance(TRANSFORMATION)
            cipher.init(Cipher.ENCRYPT_MODE, getOrCreateKey())
            val iv = cipher.iv
            val encrypted = cipher.doFinal(trimmed.toByteArray(Charsets.UTF_8))
            val combined = ByteArray(iv.size + encrypted.size)
            System.arraycopy(iv, 0, combined, 0, iv.size)
            System.arraycopy(encrypted, 0, combined, iv.size, encrypted.size)
            PREFIX + Base64.encodeToString(combined, Base64.NO_WRAP)
        }.getOrElse { "" }
    }

    /** True for a stored value that is encrypted but cannot be read now (key lost or invalidated): not the same as «no token». */
    fun isUnreadable(stored: String): Boolean {
        val trimmed = stored.trim()
        return trimmed.startsWith(PREFIX) && trimmed.length > PREFIX.length && decrypt(trimmed).isEmpty()
    }

    fun decrypt(stored: String): String {
        val trimmed = stored.trim()
        if (!trimmed.startsWith(PREFIX)) return trimmed
        return runCatching {
            val raw = Base64.decode(trimmed.removePrefix(PREFIX), Base64.NO_WRAP)
            if (raw.size <= IV_LENGTH_BYTES) return ""
            val iv = raw.copyOfRange(0, IV_LENGTH_BYTES)
            val ciphertext = raw.copyOfRange(IV_LENGTH_BYTES, raw.size)
            val cipher = Cipher.getInstance(TRANSFORMATION)
            cipher.init(Cipher.DECRYPT_MODE, getOrCreateKey(), GCMParameterSpec(TAG_LENGTH_BITS, iv))
            String(cipher.doFinal(ciphertext), Charsets.UTF_8)
        }.getOrDefault("")
    }
}
