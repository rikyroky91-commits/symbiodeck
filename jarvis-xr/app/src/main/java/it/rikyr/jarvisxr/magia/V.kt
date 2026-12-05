package it.rikyr.jarvisxr.magia

import kotlin.math.sqrt

/** Un vettore senza niente del visore, per la logica che si prova sul PC. */
data class V(val x: Float, val y: Float, val z: Float) {
  operator fun plus(o: V) = V(x + o.x, y + o.y, z + o.z)
  operator fun minus(o: V) = V(x - o.x, y - o.y, z - o.z)
  operator fun times(k: Float) = V(x * k, y * k, z * k)
  fun dot(o: V) = x * o.x + y * o.y + z * o.z
  fun cross(o: V) = V(y * o.z - z * o.y, z * o.x - x * o.z, x * o.y - y * o.x)
  fun lunghezza() = sqrt(x * x + y * y + z * z)
  fun orizzontale() = sqrt(x * x + z * z)
  fun unitario(): V {
    val l = lunghezza()
    return if (l < 1e-6f) V(0f, 0f, 0f) else this * (1f / l)
  }
}
